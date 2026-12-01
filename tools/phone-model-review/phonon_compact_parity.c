/* No speech: exhaustively compare compact decoded signs/nonzero flags and exact GEMM outputs. */
#define _GNU_SOURCE
#include "phonon2.h"
#include "blas.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

static int verify(const Weight *legacy, const Weight *compact) {
    if (legacy->kind != P2_W_FV || compact->kind != P2_W_FV || !compact->compact ||
        legacy->K != compact->K || legacy->N != compact->N) return -1;
    int K=legacy->K, N=legacy->N;
    if (memcmp(legacy->lo,compact->lo,N*sizeof(float)) || memcmp(legacy->hi,compact->hi,N*sizeof(float))) return -2;
    FiveValueB b={compact->signs,compact->flags,compact->lo,compact->hi,NULL,
                  compact->compact,compact->compact_offsets,compact->compact_kblocks};
    unsigned char signs[1024],flags[512];
    for(int panel=0;panel<N/16;panel++) for(int block=0;block<K/256;block++) {
        p2_fv_decode_block(&b,panel,block,signs,flags);
        for(int i=0;i<4096;i++) {
            int k=block*256+i/16, n=panel*16+i%16;
            int old=(legacy->signs[(size_t)k*(N/4)+n/4]>>(2*(n%4)))&3;
            int oldf=(legacy->flags[(size_t)k*(N/8)+n/8]>>(n%8))&1;
            int code=(signs[i/4]>>(2*(i%4)))&3, flag=(flags[i/8]>>(i%8))&1;
            if(old!=code || (old!=1 && oldf!=flag)) return -3;
            int clo=legacy->hi[n]>0 ? (int)lrintf(127.0f*legacy->lo[n]/legacy->hi[n]):0;
            if(clo<0)clo=0;if(clo>127)clo=127;
            if((old-1)*(oldf?127:clo)!=(code-1)*(flag?127:clo)) return -4;
        }
    }
    /* Same deterministic, nonzero input exercises real x86 packer and unchanged accumulation. */
    float *a=malloc(K*sizeof(float)),*x=calloc(N,sizeof(float)),*y=calloc(N,sizeof(float));
    if(!a||!x||!y)return -5;
    for(int k=0;k<K;k++)a[k]=(float)((k*37)%251-125)/128.0f;
    p2_wmatmul(a,legacy,x,1,1.0f,0.0f);p2_wmatmul(a,compact,y,1,1.0f,0.0f);
    int same=!memcmp(x,y,N*sizeof(float));free(a);free(x);free(y);return same?0:-6;
}
int main(int argc,char **argv) {
    if(argc!=3)return 2;
    setenv("P2_CACHE_CODES","0",1);setenv("P2_PACKED_DECODER","1",1);setenv("P2_THREADS","4",1);
    P2Engine *a=p2_engine_open(argv[1]),*b=p2_engine_open(argv[2]);
    if(!a||!b)return 3;
    int count=0;unsigned long long weights=0;
    for(int i=0;i<P2_N_BLOCKS;i++) {
        const ConformerBlock *x=&p2_engine_model(a)->enc.blocks[i],*y=&p2_engine_model(b)->enc.blocks[i];
        const Weight *u[]={&x->ff1.linear1_w,&x->ff1.linear2_w,&x->mha.qkv_w,&x->mha.pos_w,&x->mha.out_w,&x->conv.pw1_w,&x->conv.pw2_w,&x->ff2.linear1_w,&x->ff2.linear2_w};
        const Weight *v[]={&y->ff1.linear1_w,&y->ff1.linear2_w,&y->mha.qkv_w,&y->mha.pos_w,&y->mha.out_w,&y->conv.pw1_w,&y->conv.pw2_w,&y->ff2.linear1_w,&y->ff2.linear2_w};
        for(int j=0;j<9;j++) {int rc=verify(u[j],v[j]);if(rc){fprintf(stderr,"block%d matrix%d failed%d\n",i,j,rc);return 4;}count++;weights+=(unsigned long long)u[j]->K*u[j]->N;}
        fprintf(stderr,"verified block%d\n",i);
    }
    printf("{\"matrices\":%d,\"weights\":%llu,\"all_signs_nonzero_flags_codes_and_gemm_exact\":true}\n",count,weights);
    p2_engine_close(a);p2_engine_close(b);return 0;
}
