// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, float, 1, 3072>;
    
    TileT src, tmp, dst;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
            
    TASSIGN(tmp, 0x00011000);
            
        
            
    TASSIGN(dst, 0x00022000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TCOLSUM(dst, src, tmp, true);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}