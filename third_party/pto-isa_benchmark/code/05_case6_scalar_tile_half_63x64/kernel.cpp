// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, half, 63, 64, BLayout::RowMajor, 63, 64>;
    
    TileT src, dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
            
    TASSIGN(dst, 0x00020000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TDIVS(dst, (half)1.0f, src);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}