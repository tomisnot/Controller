"""verifier — t3 验证装置。

模块清单（按依赖顺序）：
    load_params        读 params/1expParams_test/* → Params dataclass
    build_expected     1:1 复刻 ControlExp_v20 的 complete_last_column +
                       writeDigitalData + writeAnalogData，输出 ExpectedTimeline
    driver             不依赖 GUI：直接驱动 Fake PyDAQmx Task，
                       把 expected.data_do/ao 写入 + StartTask + 收集 timeline
    assert_timeline    A1..A11 断言集
    plot               matplotlib 阶梯图 → PNG
    run_verification   顶层 orchestrator（golden runner 雏形）
"""
