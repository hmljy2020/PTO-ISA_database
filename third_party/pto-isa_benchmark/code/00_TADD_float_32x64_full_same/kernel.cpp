// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    using TileT = Tile<TileType::Vec, float, 32, 64, BLayout::RowMajor, 32, 64, SLayout::NoneBox, TileConfig::fractalABSize, PadValue::Null, CompactMode::Null>;
    TileT srcX, srcY, dst;
    

    
    
        
            
    TASSIGN(srcX, 0x00000000);
            
        
            
    TASSIGN(srcY, 0x00002000);
            
        
            
    TASSIGN(dst, 0x00004000);
            
        
    

    
    TADD(dst, srcX, srcY);
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}