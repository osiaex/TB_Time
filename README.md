# 时间感知 TaSRM 在淘宝用户行为数据上的实验

本仓库整理了 TaSRM 在淘宝用户行为数据上的复现、增量多时间尺度规则、共同观察窗口、时间置信度过滤、安全后件剪枝，以及最低有效支持约束的可行动帕累托规则实验。

## TaSRM 六项基础复现

仓库包含论文图 3 至图 8 对应的六项基础实验，并比较四种实现模式：

- V0 为通用 RuleGrowth 式对照。
- V1 增加 UTP。
- V2 增加 UIP 与 URP。
- V3 增加 UEIP 和 CountMap。

| 论文图 | 复现实验 |
| --- | --- |
| 图 3 | 不同最小支持度下的运行时间 |
| 图 4 | 左右扩展函数调用次数 |
| 图 5 | Java 堆峰值 |
| 图 6 | 双侧目标查询随用户规模变化 |
| 图 7 | 仅限制前件的目标查询 |
| 图 8 | 仅限制后件的目标查询 |

六项实验的完整配置、结果解释和重跑命令见 [experiments/README.md](experiments/README.md)。四个版本的逐配置规则输出全部保存在 `experiments/results/`，并通过完整规则行比较和小库穷举检查。

## 当前结论

传统 TaSRM 只给出规则的最终支持度和置信度。本实验为每条规则增加 6、24、48、72 小时置信度曲线，并在搜索节点中增量维护前件与后件完成位置。

时间约束下的搜索先完成前件扩展，再进行后件扩展。前件固定后，增加后件不会提高指定窗口的时间置信度，因此低于门槛的后件分支可以安全剪除。

在固定 10,000 名用户的两类目投影上，最小支持计数为 5、最低普通置信度为 0.15 时产生 104 条候选规则。取支持度最高的 100 条分析，24 小时时间置信度达到 0.32 的有 35 条。

| 指标 | 无时间约束 | 24 小时置信度 ≥ 0.32 |
| --- | ---: | ---: |
| 全部候选规则 | 104 | 37 |
| 搜索扩展次数 | 373 | 166 |
| 8 次运行的耗时中位数 | 0.2195 秒 | 0.1660 秒 |
| 8 次运行的堆峰值中位数 | 22.59 MiB | 20.69 MiB |

过滤运行安全剪掉 129 个后件分支。输出规则集合与对 104 条候选规则进行事后过滤完全一致。

最终可行动帕累托模式固定预测后件，以覆盖率和 1–24 小时可行动置信度为两个目标，要求每 10,000 名用户至少 10 次可行动命中，并限制前件最多包含 3 项。最低命中数由训练—测试敏感性实验选择，提前量只作附加报告。

固定种子抽取的前 10,000 名用户用于发现规则，后 10,000 名用户用于独立测试。五个购买目标共产生 419 条候选、29 条可行动有效规则和 14 条训练前沿；14 条规则在测试集上全部继续达到最低命中要求，其中 12 条仍属于测试前沿。10,000–20,000 用户规模实验中，安全剪枝减少约 49%–57% 的扩展，但耗时和内存没有一致改善。

## 仓库内容

- `experiments/src/TaSRM_V3.java` 包含时间投影、状态复用、搜索重排与安全剪枝。
- `experiments/src/RunTemporal.java` 是时间实验入口。
- `experiments/benchmark.py`、`query_thresholds.py` 和 `plot.py` 复现图 3 至图 8。
- `experiments/check.py` 和 `check_projection.py` 验证六项基础实验的规则完整性。
- `experiments/check_temporal.py` 使用穷举、冲突反例和随机数据库验证正确性。
- `experiments/temporal_100_rule_experiment.py` 自动生成两类目时间投影并复现 100 条规则实验。
- `experiments/pareto_integrated_experiment.py` 验证并交替测量算法内置的可行动帕累托搜索。
- `experiments/pareto_actionability_pilot.py` 独立重算时间与帕累托指标。
- `experiments/actionable_pareto_full_evaluation.py` 完成独立测试、五目标、参数、消融和规模实验。
- `experiments/results/` 保存精选汇总、逐次测量、规则文本和图表。
- `patches/timestamp-support.patch` 为上游 Sequence 与 SequenceDatabase 增加时间戳支持。

## 数据

原始 Parquet、生成的完整序列、采样序列和 Java 编译产物不进入仓库。它们合计约 3.2 GiB，其中 `data/` 约 2.89 GiB，`experiments/work/` 约 301 MiB。

将淘宝用户行为 Parquet 文件放置为：

```text
data/raw/user_behavior.parquet
```

需要以下字段：

```text
user_id, category_id, behavior, event_at
```

实验使用北京时间 2017-11-25 至 2017-12-03 的事件，固定随机种子为 649。

## 环境与复现

依赖 Python 3、JDK 21，以及 `requirements.txt` 中的 Python 包。

```powershell
git clone https://github.com/DSI-Lab1/TaSRM.git TaSRM
git -C TaSRM checkout d707434
git -C TaSRM apply ../patches/timestamp-support.patch

python -m pip install -r requirements.txt
Set-Location experiments
New-Item -ItemType Directory -Force work | Out-Null

python timed_sample.py
$deps = Get-ChildItem ../TaSRM/code/*.java -Exclude MainTest.java,TaSRM.java
& 'C:/Program Files/Android Studio/jbr/bin/javac.exe' -encoding UTF-8 -d work $deps.FullName src/Run.java src/RunTemporal.java src/TaSRM_V3.java

python check.py
python check_temporal.py
python temporal_100_rule_experiment.py
python pareto_integrated_experiment.py
python actionable_pareto_full_evaluation.py
python plot_actionable.py
```

## 主要结果

- [100 条规则汇总](experiments/results/temporal-100-rule-summary.csv)
- [16 次交替运行记录](experiments/results/temporal-100-rule-runs.csv)
- [固定 100 条规则样本](experiments/results/temporal-100-rule-sample.txt)
- [24 小时过滤结果](experiments/results/temporal-100-rules-24h-filtered.txt)
- [六项基础复现指标](experiments/results/metrics.csv)
- [图 7、图 8 支持度补测](experiments/results/query_thresholds.csv)
- [市场时钟诊断](experiments/results/market_clock_report.md)
- [可行动帕累托报告](experiments/results/pareto-actionability-report.md)
- [帕累托搜索汇总](experiments/results/pareto-integrated-summary.csv)
- [可行动帕累托完整验证](experiments/results/actionable-full-evaluation-report.md)
- [图9：消融与规则压缩](experiments/results/fig9_actionable_ablation.png)
- [图10：五目标独立测试](experiments/results/fig10_independent_test.png)
- [图11：训练—测试帕累托规则移动](experiments/results/fig11_pareto_train_test.png)
- [图12：参数敏感性](experiments/results/fig12_parameter_sensitivity.png)
- [图13：规模效率](experiments/results/fig13_actionable_scaling.png)

## 上游说明

算法基于 DSI-Lab1/TaSRM 的提交 `d707434`。上游代码不复制进本仓库，时间戳改动以补丁形式提供。使用和再发布上游内容时应遵循其仓库条款。
