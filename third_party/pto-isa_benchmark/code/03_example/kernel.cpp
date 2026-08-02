// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileY = Tile<TileType::Vec, int16_t, 15, 192>;
    
    TileY srcA, dst;
    

    
    
        
            
    TASSIGN(srcA, 0X0000);
            
        
            
    TASSIGN(dst, 0X1000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TADDS(dst, srcA, 0.0);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}