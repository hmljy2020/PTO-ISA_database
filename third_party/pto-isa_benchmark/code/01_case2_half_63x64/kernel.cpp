// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, half, 63, 64>;
    
    TileT srcA, dst;
    

    
    
        
            
    TASSIGN(srcA, 0x00000000);
            
        
            
    TASSIGN(dst, 0x00028000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TMULS(dst, srcA, half{1.0f});
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}