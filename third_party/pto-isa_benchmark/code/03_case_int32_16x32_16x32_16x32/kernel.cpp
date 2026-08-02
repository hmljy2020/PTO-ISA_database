// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Vec, int32_t, 16, 32, BLayout::RowMajor, 16, 32>;
    
    TileS src0, src1;
    
    
    using TileD = Tile<TileType::Vec, uint8_t, 16, 32, BLayout::RowMajor, 16, 4>;
    
    TileD dst;
    

    
    
        
            
    TASSIGN(src0, 0x00000000);
            
        
            
    TASSIGN(src1, 0x00020000);
            
        
    
        
            
    TASSIGN(dst, 0x00040000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TCMP(dst, src0, src1, CmpMode::EQ);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}