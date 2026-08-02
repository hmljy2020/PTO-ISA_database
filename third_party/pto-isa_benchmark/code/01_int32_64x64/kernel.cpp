// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileT = Tile<TileType::Vec, int32_t, 64, 64>;
    
    TileT srcX, srcY, dst;
    

    
    
        
            
    TASSIGN(srcX, 0x00000000);
            
        
            
    TASSIGN(srcY, 0x00004000);
            
        
            
    TASSIGN(dst, 0x00008000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TMUL(dst, srcX, srcY);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}