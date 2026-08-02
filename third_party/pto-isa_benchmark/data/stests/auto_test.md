Do profiling for pto-isa costmodel stests and find costmodel accuracy
- understand how to use /home/chao/pto-isa_benchmark
- stests are in /home/chao/pto-isa/tests/costmodel/st/testcase/a2a3/t*

deal with them one by one, when processing t*:
    read t*/t*.cpp, collect test case inputs with NO_PROFILING data
    profiling:
        1. cd /home/chao/pto-isa_benchmark
        2. generate yaml inputs in /home/chao/pto-isa_benchmark/data/inputs.yaml
            **IMPORTANT**: select correct kernel arch: dav-c220-vec, dav-c220-cube, dav-c220 (mixed), it can be referred from tile_groups - Loc, if not sure ASK ME. 
        3. bash run.sh, outputs goes to results.csv (run it in pto conda environment)
        4. collect results in results.csv (vector -> aiv_vec_cycles, data movements -> *_mte..., ... if not sure which term, ask me)
        5. bash copy.sh t*, copy them into /home/chao/pto-isa_benchmark/data/stests.
    fill in profiling data in t*.cpp.
    if enevironment is available:
        run python tests/run_costmodel.py --testcase t* --clean --log-level 2
        collect precision in build/result.out
        fill in the accuracy data in t*.cpp
    else:
        skip this step, DO NOT TRY TO SOLVE ENVIRONMENT
    IF ANYTHING FAILED, record it, continue to next case.
    IF TEST CASE CANNOT BE GENERATE by current benchmark framework using yaml file, record it, and SKIP.

DO NOT MODIFY ANY OTHER FILES besides above files
