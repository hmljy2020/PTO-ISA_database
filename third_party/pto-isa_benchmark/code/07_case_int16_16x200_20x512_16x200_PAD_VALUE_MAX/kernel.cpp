// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, int16_t, 20, 512, BLayout::RowMajor, 16, 200, SLayout::NoneBox, 512, PadValue::Max>;
    
    TileT dst, src0, src1;
    

    
    
        
            
    TASSIGN(dst, 0x00000000);
            
        
            
    TASSIGN(src0, 0x00020000);
            
        
            
    TASSIGN(src1, 0x00040000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TMAX(dst, src0, src1);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}