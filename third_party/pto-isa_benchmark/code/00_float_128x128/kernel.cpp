// 
#include <pto/pto-inst.hpp>
#include <pto/common/constants.hpp>
#include "acl/acl.h"

using namespace pto;

extern "C" __global__ AICORE void Kernel( __gm__ uint8_t *foo) {
    
    

    
    
    
    using TileS = Tile<TileType::Vec, float, 128, 128>;
    
    TileS src;
    
    
    using TileD = Tile<TileType::Vec, float, 128, 128>;
    
    TileD dst, tmp;
    

    
    
        
            
    TASSIGN(src, 0x00000000);
            
        
    
        
            
    TASSIGN(dst, 0x00020000);
            
        
            
    TASSIGN(tmp, 0x00030000);
            
        
    

    
    //for (int i=0; i<1000; i++) {
    TTRANS(dst, src, tmp);
    //}
}

void LaunchKernel( __gm__ uint8_t *foo, void *stream)
{
    Kernel<<<1, nullptr, stream>>>( foo);
}