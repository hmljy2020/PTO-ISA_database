// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Vec, half, 32, 16>;
    
    TileS src;
    
    
    using TileI = Tile<TileType::Vec, uint32_t, 32, 16>;
    
    TileI idx;
    
    
    using TileD = Tile<TileType::Vec, half, 32, 64>;
    
    TileD dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
    
        
            
    TASSIGN(idx, 0x00000400);
            
        
    
        
            
    TASSIGN(dst, 0x00000C00);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSORT32(dst, src, idx);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}