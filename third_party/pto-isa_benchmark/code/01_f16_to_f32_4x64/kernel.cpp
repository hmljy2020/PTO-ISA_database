// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileSrc = Tile<TileType::Vec, half, 4, 64>;
    
    TileSrc srcA;
    
    
    using TileDst = Tile<TileType::Vec, float, 4, 64>;
    
    TileDst dst;
    

    
    
        
            
    TASSIGN(srcA, 0x00000000);
            
        
    
        
            
    TASSIGN(dst, 0x00008000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TCVT(dst, srcA, RoundMode::CAST_NONE);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}