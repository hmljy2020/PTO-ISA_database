// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Vec, half, 63, 64, BLayout::RowMajor, 63, 64>;
    
    TileS src;
    
    
    using TileD = Tile<TileType::Vec, half, 63, 128, BLayout::RowMajor, 63, 64>;
    
    TileD dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
    
        
            
    TASSIGN(dst, 0x00020000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSUBS(dst, src, (half)1.0f);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}