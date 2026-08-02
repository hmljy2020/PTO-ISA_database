// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, half, 4, 128>;
    
    TileT dst, src0, src1;
    
    
    using TileM = Tile<TileType::Vec, uint8_t, 4, 32>;
    
    TileM mask;
    
    
    using TileTmp = Tile<TileType::Vec, uint8_t, 1, 32>;
    
    TileTmp tmp;
    

    
    
        
            
    TASSIGN(dst, 0x00000000);
            
        
            
    TASSIGN(src0, 0x00004000);
            
        
            
    TASSIGN(src1, 0x00008000);
            
        
    
        
            
    TASSIGN(mask, 0x0000C000);
            
        
    
        
            
    TASSIGN(tmp, 0x0000E000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSEL(dst, mask, src0, src1, tmp);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}