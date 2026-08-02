// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, float, 32, 32, BLayout::RowMajor>;
    
    TileT src0, src1, dst;
    

    
    
        
            
    TASSIGN(src0, 0x00000000);
            
        
            
    TASSIGN(src1, 0x00001000);
            
        
            
    TASSIGN(dst, 0x00002000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TDIV(dst, src0, src1);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}