// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileD = Tile<TileType::Vec, float, 1, 8192, BLayout::RowMajor, 1, 8192>;
    
    TileD dst;
    
    
    using TileM = Tile<TileType::Vec, uint8_t, 1, 4096, BLayout::RowMajor, 1, 4096>;
    
    TileM mask;
    
    
    using TileS = Tile<TileType::Vec, float, 1, 8192, BLayout::RowMajor, 1, 8192>;
    
    TileS src;
    
    
    using TileT = Tile<TileType::Vec, uint8_t, 1, 32, BLayout::RowMajor, 1, 32>;
    
    TileT tmp;
    

    
    
        
            
    TASSIGN(dst, 0x00000000);
            
        
    
        
            
    TASSIGN(mask, 0x00020000);
            
        
    
        
            
    TASSIGN(src, 0x00040000);
            
        
    
        
            
    TASSIGN(tmp, 0x00060000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSELS(dst, mask, src, tmp, 1.0f);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}