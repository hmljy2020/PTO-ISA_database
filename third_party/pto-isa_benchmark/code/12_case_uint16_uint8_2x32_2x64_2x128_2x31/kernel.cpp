// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileD = Tile<TileType::Vec, uint16_t, 2, 32, BLayout::RowMajor, 2, 31>;
    
    TileD dst;
    
    
    using TileM = Tile<TileType::Vec, uint8_t, 2, 64, BLayout::RowMajor, 2, 64>;
    
    TileM mask;
    
    
    using TileS = Tile<TileType::Vec, uint16_t, 2, 128, BLayout::RowMajor, 2, 31>;
    
    TileS src;
    
    
    using TileT = Tile<TileType::Vec, uint8_t, 1, 32, BLayout::RowMajor, 1, 32>;
    
    TileT tmp;
    

    
    
        
            
    TASSIGN(dst, 0x00000000);
            
        
    
        
            
    TASSIGN(mask, 0x00020000);
            
        
    
        
            
    TASSIGN(src, 0x00040000);
            
        
    
        
            
    TASSIGN(tmp, 0x00060000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSELS(dst, mask, src, tmp, 1);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}