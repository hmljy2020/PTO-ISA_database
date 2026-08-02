// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Vec, float, 256, 16, BLayout::RowMajor, 256, 16>;
    
    TileS src;
    
    
    using TileD = Tile<TileType::Vec, float, 256, 32, BLayout::RowMajor, 256, 16>;
    
    TileD dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
    
        
            
    TASSIGN(dst, 0x00020000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSUBS(dst, src, 1.0f);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}