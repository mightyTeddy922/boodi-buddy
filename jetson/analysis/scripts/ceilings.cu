// Independent empirical reference rates, not device specifications or model counters.
#include <cuda_runtime.h>
#include <cuda_fp16.h>
#include <cublas_v2.h>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <random>

#define CHECK(call) do { auto status = (call); if (status != 0) { \
  fprintf(stderr,"%s failed (%d)\n", #call, int(status)); exit(1); } } while (0)

__global__ void copy_vectors(float4 *dst, const float4 *src, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) dst[i] = src[i];
}

template<typename Run> void measure(const char *name, double work, Run run) {
    cudaEvent_t start, stop;
    CHECK(cudaEventCreate(&start));
    CHECK(cudaEventCreate(&stop));
    // Sustain load through DVFS ramp-up, then keep all three timed trials.
    CHECK(cudaEventRecord(start));
    float warm_ms=0;
    while (warm_ms < 2000) {
        for (int i=0; i<100; ++i) run();
        CHECK(cudaEventRecord(stop));
        CHECK(cudaEventSynchronize(stop));
        CHECK(cudaEventElapsedTime(&warm_ms, start, stop));
    }
    for (int t=1; t<=3; ++t) {
        CHECK(cudaEventRecord(start));
        for (int i=0; i<200; ++i) run();
        CHECK(cudaEventRecord(stop));
        CHECK(cudaEventSynchronize(stop));
        float ms;
        CHECK(cudaEventElapsedTime(&ms, start, stop));
        printf("%s,%d,%.0f,%.7f,%.5f\n", name,t,work,ms/200.,work*200./ms/1.e6);
    }
    CHECK(cudaEventDestroy(start));
    CHECK(cudaEventDestroy(stop));
}

int main() {
    constexpr int N=2048, bytes=32*1024*1024, count=bytes/sizeof(float4);
    float4 *a, *b;
    CHECK(cudaMalloc(&a,bytes));
    CHECK(cudaMalloc(&b,bytes));
    std::mt19937 generator(12);
    std::uniform_real_distribution<float> uniform(-0.1f,0.1f);
    std::vector<__half> x(bytes/sizeof(__half));
    for (auto &v:x) v=__float2half(uniform(generator));
    CHECK(cudaMemcpy(a,x.data(),bytes,cudaMemcpyHostToDevice));
    puts("metric,trial,work_per_launch,mean_ms,rate");
    measure("copy_GB_s", 2.*bytes, [&](){ copy_vectors<<<count/256,256>>>(b,a,count); });
    cublasHandle_t h;
    CHECK(cublasCreate(&h));
    const float one=1, zero=0;
    // Distinct FP16 input matrices within a. FP32 accumulation, FP16 output.
    auto m=reinterpret_cast<const __half*>(a);
    measure("gemm_GFLOP_s",2.*N*N*N,[&](){
        CHECK(cublasGemmEx(h,CUBLAS_OP_N,CUBLAS_OP_N,N,N,N,&one,m,CUDA_R_16F,N,
              m+N*N,CUDA_R_16F,N,&zero,b,CUDA_R_16F,N,CUBLAS_COMPUTE_32F,CUBLAS_GEMM_DEFAULT));
    });
    CHECK(cublasDestroy(h));
    CHECK(cudaFree(b));
    CHECK(cudaFree(a));
}
