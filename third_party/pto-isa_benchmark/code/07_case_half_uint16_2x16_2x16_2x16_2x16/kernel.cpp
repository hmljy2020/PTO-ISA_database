// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileD = Tile<TileType::Vec, half, 2, 16, BLayout::RowMajor, 2, 16>;
    
    TileD dst;
    
    
    using TileM = Tile<TileType::Vec, uint16_t, 2, 16, BLayout::RowMajor, 2, 16>;
    
    TileM mask;
    
    
    using TileS = Tile<TileType::Vec, half, 2, 16, BLayout::RowMajor, 2, 16>;
    
    TileS src;
    
    
    using TileT = Tile<TileType::Vec, uint8_t, 1, 32, BLayout::RowMajor, 1, 32>;
    
    TileT tmp;
    

    
    
        
            
    TASSIGN(dst, 0x00000000);
            
        
    
        
            
    TASSIGN(mask, 0x00020000);
            
        
    
        
            
    TASSIGN(src, 0x00040000);
            
        
    
        
            
    TASSIGN(tmp, 0x00060000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSELS(dst, mask, src, tmp, (half)1.0f);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}