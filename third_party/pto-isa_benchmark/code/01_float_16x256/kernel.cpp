// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, float, 16, 256>;
    
    TileT srcA, tmp, dst;
    

    
    
        
            
    TASSIGN(srcA, 0x00000000);
            
        
            
    TASSIGN(tmp, 0x00004000);
            
        
            
    TASSIGN(dst, 0x00008000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TROWSUM(dst, srcA, tmp);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}