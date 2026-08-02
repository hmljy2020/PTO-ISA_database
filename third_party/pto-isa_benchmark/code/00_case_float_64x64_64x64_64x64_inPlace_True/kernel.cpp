// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, float, 64, 64, BLayout::RowMajor>;
    
    TileT src, dst;
    
    
    using TileTmp = Tile<TileType::Vec, float, 1, 8, BLayout::RowMajor>;
    
    TileTmp tmp;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
            
    TASSIGN(dst, 0x00000000);
            
        
    
        
            
    TASSIGN(tmp, 0x00020000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TRSQRT(dst, src, tmp);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}