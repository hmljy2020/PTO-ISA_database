// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Vec, int32_t, 31, 128, BLayout::RowMajor, 31, 128>;
    
    TileS src;
    
    
    using TileD = Tile<TileType::Vec, int32_t, 31, 256, BLayout::RowMajor, 31, 128>;
    
    TileD dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
    
        
            
    TASSIGN(dst, 0x00020000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TSUBS(dst, src, 1);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}