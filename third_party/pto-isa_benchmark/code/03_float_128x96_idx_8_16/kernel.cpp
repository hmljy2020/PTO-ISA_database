// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Mat, float, 128, 96, BLayout::RowMajor, 128, 96, SLayout::NoneBox, 512>;
    
    TileS src;
    
    
    using TileD = Tile<TileType::Mat, float, 128, 96, BLayout::RowMajor, 120, 80, SLayout::NoneBox, 512>;
    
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