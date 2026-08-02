// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Mat, half, 32, 32, BLayout::RowMajor, 32, 32, SLayout::NoneBox, 512>;
    
    TileS src;
    
    
    using TileD = Tile<TileType::Mat, half, 32, 32, BLayout::RowMajor, 24, 16, SLayout::NoneBox, 512>;
    
    TileD dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
    
        
            
    TASSIGN(dst, 0x00010000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TEXTRACT(dst, src, 8, 16);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}