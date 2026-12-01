"""Exact Bark Plus values -> existing Phonon C weights, one matrix at a time.

Five-symbol matrices remain bit planes. Four seven-symbol FFN matrices use the
engine's existing FP32 weight kind. Decoder 5/6-bit integers widen exactly to
int8. This converter never materializes the whole model in FP32.
"""
import argparse
import hashlib
import importlib.util
import json
import lzma
import mmap
from pathlib import Path
import resource
import shutil

import numpy as np


class Bark:
    def __init__(self, directory):
        spec = importlib.util.spec_from_file_location("bark_loader", directory / "bark_loader.py")
        self.loader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.loader)
        self.file = (directory / "model.bark").open("rb")
        self.data = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
        if hashlib.sha256(self.data).hexdigest() != "fdd9f1052e4fdead07d71e8cd2138813eb0c209fd6ff8b1b6f47737e1e501857":
            raise ValueError("Bark Plus pinned container checksum mismatch")
        length = int.from_bytes(self.data[:8], "little")
        header = json.loads(self.data[8:8 + length])
        assert header["format"] == "bark-levels-v3"
        self.config = json.loads(header["config"])
        self.records = {}
        offset = length + 8
        for entry in header["index"]:
            self.records[entry["n"]] = (entry, offset)
            offset += entry["b"] + sum(entry.get(k, 0) for k in ("lev", "s", "meta"))
        assert offset == len(self.data)

    def parts(self, name):
        entry, offset = self.records[name]
        result = {}
        keys = ["lev", "meta", "b"] if entry["k"] == "levels2" else (
            ["s", "meta", "b"] if entry["k"].startswith("ansint") else ["b"])
        for key in keys:
            value = self.data[offset:offset + entry[key]]
            offset += entry[key]
            if entry.get({"lev": "zl", "s": "zs", "b": "zr"}.get(key, "")):
                value = lzma.decompress(value)
            result[key] = value
        return entry, result

    def levels(self, name):
        entry, parts = self.parts(name)
        assert entry["k"] == "levels2"
        rows, cols = entry["shape"][0], int(np.prod(entry["shape"][1:]))
        count = entry["K"]
        levels = np.frombuffer(parts["lev"], np.float16).reshape(rows, count).copy()
        nbytes = (cols * 4 + 7) // 8
        packed = np.frombuffer(parts["meta"][:nbytes], np.uint8)
        bits = np.unpackbits(packed)[:cols * 4].reshape(cols, 4)
        classes = np.packbits(np.concatenate([np.zeros((cols, 4), np.uint8), bits], 1), axis=1)[:, 0]
        counts = np.frombuffer(parts["meta"][nbytes:], np.uint32).reshape(16, 2 * count + 1).astype(np.float64)
        words = np.frombuffer(parts["b"], np.uint32).copy()
        return levels, self.loader._decode_codes(classes, counts, words, rows, cols)

    def integers(self, name):
        import constriction
        entry, parts = self.parts(name)
        assert entry["k"].startswith("ansint")
        bits = int(entry["k"][6:])
        scale = np.frombuffer(parts["s"], np.float16).astype(np.float32)
        counts = np.frombuffer(parts["meta"], np.uint32).astype(np.float64)
        model = constriction.stream.model.Categorical(counts / counts.sum(), perfect=False)
        words = np.frombuffer(parts["b"], np.uint32).copy()
        symbols = constriction.stream.stack.AnsCoder(words).decode(model, int(np.prod(entry["shape"])))
        values = symbols.astype(np.int32) - (2 ** (bits - 1) - 1)
        assert values.min() >= -128 and values.max() <= 127
        return values.astype(np.int8).reshape(entry["shape"]), scale

    def floats(self, name):
        entry = self.records[name][0]
        if entry["k"] == "levels2":
            levels, codes = self.levels(name)
            return self.loader._levels_to_weights(levels, codes).reshape(entry["shape"])
        if entry["k"].startswith("ansint"):
            values, scale = self.integers(name)
            return (values.reshape(len(scale), -1).astype(np.float32) * scale[:, None]).reshape(entry["shape"])
        entry, parts = self.parts(name)
        assert entry["k"] == "raw"
        dtype = {"torch.int64": np.int64, "torch.int32": np.int32}.get(entry["dtype"], np.float16)
        return np.frombuffer(parts["b"], dtype).reshape(entry["shape"]).astype(np.float32)


class Writer:
    def __init__(self, path):
        self.file = path.open("wb")
        self.entries = {}
        self.checked = 0

    def put(self, value):
        self.file.write(b"\0" * (-self.file.tell() % 64))
        offset = self.file.tell()
        self.file.write(np.ascontiguousarray(value).tobytes())
        return offset

    def floats(self, name, value):
        value = np.asarray(value, np.float32)
        self.entries[name] = {"dtype": "float32", "shape": list(value.shape),
                              "numel": value.size, "offset": self.put(value)}

    def integers(self, name, bark, source, transpose=False):
        values, scales = bark.integers(source)
        expected = bark.floats(source)
        assert np.array_equal(values.astype(np.float32) * scales[:, None], expected)
        if transpose:
            values = values.T
        self.entries[name] = {"dtype": "int8", "shape": list(values.shape),
                              "offset": self.put(values), "scales_offset": self.put(scales)}
        self.checked += 1

    def levels(self, name, bark, sources):
        unpacked = [bark.levels(source) for source in sources]
        counts = {levels.shape[1] for levels, _ in unpacked}
        assert len(counts) == 1
        if counts == {3}:
            assert len(sources) == 1
            value = bark.loader._levels_to_weights(*unpacked[0])
            self.floats(name, value.T)
            self.checked += 1
            return
        assert counts == {2}
        levels = np.concatenate([level for level, _ in unpacked]).astype(np.float32)
        codes = np.concatenate([code for _, code in unpacked])
        rows, cols = codes.shape
        assert rows % 16 == 0
        signs = np.where(codes == 0, 1, np.where(codes <= 2, 2, 0)).astype(np.uint8)
        flags = np.logical_or(codes == 2, codes == 4).astype(np.uint8)
        # Reconstruct every value before packing: trained zero/sign/magnitude
        # are exact. No row-level ratios are rounded to an int8 grid here.
        reconstructed = (signs.astype(np.int8) - 1).astype(np.float32) * np.where(
            flags, levels[:, 1, None], levels[:, 0, None])
        expected = bark.loader._levels_to_weights(levels, codes)
        assert reconstructed.tobytes() == expected.tobytes(), name
        flat_signs = signs.T.copy().reshape(-1, 4)
        packed_signs = np.bitwise_or.reduce(flat_signs << np.array([0, 2, 4, 6], np.uint8), axis=1)
        flat_flags = flags.T.copy().reshape(-1, 8)
        packed_flags = np.bitwise_or.reduce(flat_flags << np.arange(8, dtype=np.uint8), axis=1)
        self.entries[name] = {"dtype": "five_value", "shape": [cols, rows],
                              "signs_offset": self.put(packed_signs), "flags_offset": self.put(packed_flags),
                              "lo_offset": self.put(levels[:, 0]), "hi_offset": self.put(levels[:, 1])}
        self.checked += len(sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("tokenizer", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    if args.destination.resolve().is_relative_to(repo) or args.destination.exists():
        parser.error("new output directory must be outside the repository")
    bark = Bark(args.source)
    config = bark.config
    assert config["encoder_config"]["num_hidden_layers"] == 24
    assert config["encoder_config"]["hidden_size"] == 1024 and config["vocab_size"] == 8193
    args.destination.mkdir(parents=True)
    writer = Writer(args.destination / "weights.bin")
    for layer in (0, 2, 5, 3, 6):
        for suffix in ("weight", "bias"):
            writer.floats(f"subsampling.conv.{layer}.{suffix}", bark.floats(f"encoder.subsampling.layers.{layer}.{suffix}"))
    writer.integers("subsampling.linear.weight", bark, "encoder.subsampling.linear.weight", True)
    writer.floats("subsampling.linear.bias", bark.floats("encoder.subsampling.linear.bias"))
    for layer in range(24):
        print("encoder block", layer + 1, "/ 24", flush=True)
        source, target = f"encoder.layers.{layer}", f"layers.{layer}"
        for norm in ("norm_feed_forward1", "norm_self_att", "norm_conv", "norm_feed_forward2", "norm_out"):
            for suffix in ("weight", "bias"):
                writer.floats(f"{target}.{norm}.{suffix}", bark.floats(f"{source}.{norm}.{suffix}"))
        for ff in ("feed_forward1", "feed_forward2"):
            for linear in ("linear1", "linear2"):
                writer.levels(f"{target}.{ff}.{linear}.weight", bark, [f"{source}.{ff}.{linear}.weight"])
        writer.levels(f"{target}.self_attn.qkv_proj.weight", bark,
                      [f"{source}.self_attn.{part}.weight" for part in ("q_proj", "k_proj", "v_proj")])
        for part in ("relative_k_proj", "o_proj"):
            writer.levels(f"{target}.self_attn.{part}.weight", bark, [f"{source}.self_attn.{part}.weight"])
        for part in ("bias_u", "bias_v"):
            writer.floats(f"{target}.self_attn.{part}", bark.floats(f"{source}.self_attn.{part}"))
        for part in ("pointwise_conv1", "pointwise_conv2"):
            writer.levels(f"{target}.conv.{part}.weight", bark, [f"{source}.conv.{part}.weight"])
        gamma = bark.floats(f"{source}.conv.norm.weight").astype(np.float64)
        beta = bark.floats(f"{source}.conv.norm.bias").astype(np.float64)
        mean = bark.floats(f"{source}.conv.norm.running_mean").astype(np.float64)
        variance = bark.floats(f"{source}.conv.norm.running_var").astype(np.float64)
        scale = gamma / np.sqrt(variance + 1e-5)
        depthwise = bark.floats(f"{source}.conv.depthwise_conv.weight").reshape(1024, 9).astype(np.float64)
        writer.floats(f"{target}.conv.depthwise_conv.weight", depthwise * scale[:, None])
        writer.floats(f"{target}.conv.depthwise_conv.bias", beta - mean * scale)
    writer.integers("encoder_projector.weight", bark, "encoder_projector.weight", True)
    writer.floats("encoder_projector.bias", bark.floats("encoder_projector.bias"))
    writer.integers("decoder.embedding.weight", bark, "decoder.embedding.weight")
    for layer in (0, 1):
        for part in ("weight_ih", "weight_hh"):
            name = f"decoder.lstm.{part}_l{layer}"
            writer.integers(name, bark, name)
        for part in ("bias_ih", "bias_hh"):
            name = f"decoder.lstm.{part}_l{layer}"
            writer.floats(name, bark.floats(name))
    for part in ("decoder.decoder_projector", "joint.head"):
        writer.integers(f"{part}.weight", bark, f"{part}.weight")
        writer.floats(f"{part}.bias", bark.floats(f"{part}.bias"))
    writer.entries["_meta"] = {"format": "phonon-2-c-weights-v1", "base_model": "nvidia/parakeet-tdt-0.6b-v3",
                               "license": "cc-by-nc-4.0", "converter": "bark_to_phonon.py",
                               "source": "LoyalAI/Underdog-Bark-3.0-Plus", "seven_symbol_fallback": "four FP32 matrices"}
    writer.file.close()
    (args.destination / "weights.json").write_text(json.dumps(writer.entries, indent=2) + "\n")
    vocab = json.loads(args.tokenizer.read_text())["model"]["vocab"]
    assert len(vocab) == 8192 and sorted(vocab.values()) == list(range(8192))
    tokens = [token for token, index in sorted(vocab.items(), key=lambda item: item[1])] + ["<blank>"]
    (args.destination / "tokens.txt").write_text("\n".join(tokens) + "\n")
    for name in ("LICENSE", "NOTICE", "SOURCE.json"):
        shutil.copy2(args.source / name, args.destination / name)
    report = {"matrices_value_checked": writer.checked,
              "weights_bytes": (args.destination / "weights.bin").stat().st_size,
              "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              "kind_counts": {kind: sum(e.get("dtype") == kind for e in writer.entries.values())
                              for kind in ("five_value", "int8", "float32")},
              "source": str(args.source), "destination": str(args.destination)}
    hashes = {}
    for name in ("weights.bin", "weights.json", "tokens.txt"):
        with (args.destination / name).open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    report["sha256"] = hashes
    (args.destination / "CONVERSION.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.destination / "SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name, digest in hashes.items()))
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
