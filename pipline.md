## 0.Pubmed查分类文献数量
```bash
# 指令
python .\step0_scout_pubmed.py
# 结果
[青枯病] ✓ 2272 条
[靶点方向] ✓ 1633 条 ✅️Ralstonia solanacearum AND (virulence OR pathogenicity OR virulence factor)
[群体感应] ✓ 126 条
[T3SS相关] ✓ 290 条
[EPS相关] ✓ 78 条
[抗菌分子] ✓ 776 条 ✅️Ralstonia solanacearum AND (antimicrobial OR biocontrol OR inhibit)
[脂肽] ✓ 43 条
[精油] ✓ 22 条
[抗菌肽] ✓ 44 条
[植物病原菌靶点] ✓ 9775 条
```
##  1.靶点库1630篇
```bash
python step1_download_papers.py --query "Ralstonia solanacearum AND (virulence OR pathogenicity OR virulence factor)" --output targets_raw.csv --max 1630
```
- 文件:memo:targets_raw.csv | **标题+摘要+PMID**

## 2.分子库774篇
```bash
python step1_download_papers.py --query "Ralstonia solanacearum AND (antimicrobial OR biocontrol OR inhibit)" --output molecules_raw.csv --max 774
```
- 文件:memo:molecules_raw.csv | **标题+摘要+PMID**

## 3.LLM抽取abstract
配置API key
```bash
$env:DEEPSEEK_API_KEY="sk-***"
del 文件
```
**测试LLM抽取**
```bash
# 测试5篇
python -c "import pandas as pd; pd.read_csv('molecules_raw.csv').head(5).to_csv('test_5.csv', index=False)"
python batch_abstract_parser_deepseek1.py --input test_5.csv --output test_5.xlsx --checkpoint ckpt_test.jsonl
```
- :memo:test_5.csv:5篇测试文件
- :memo:test_5.xlsx:抽取结果

**分子抽取**
```bash
# 运行
python batch_abstract_parser_deepseek1.py --input molecules_raw.csv --output molecules_extracted_v4_pro.xlsx --checkpoint ckpt_molecules_v4_pro.jsonl

# 结果
📊 最终统计：
   总处理：774 篇
   ├─ 相关论文：440 篇
   │  ├─ 提及靶点：227 条
   │  └─ 提及分子：525 条
   ├─ 不相关论文：334 篇（已过滤）
   └─ 处理失败：28 篇
📁 Excel sheets：
   • 靶点库_WS1：227 条记录
   • 分子肽库_WS2：525 条记录
   • 处理失败_需人工检查：28 条
# 断点续+--resume
python batch_abstract_parser_deepseek.py --input molecules_raw.csv --output molecules_extracted.xlsx --checkpoint ckpt_molecules.jsonl --resume
```
- :memo:ckpt_molecules_v4_pro.jsonl:抽取信息
- :memo:molecules_extracted_v4_pro.xlsx:抽取结果



**靶点抽取**
```bash
# 运行
python batch_abstract_parser_deepseek1.py --input targets_raw.csv --output targets_extracted.xlsx --checkpoint ckpt_targets.jsonl

# 结果
📊 最终统计：
   总处理：1630 篇
   ├─ 相关论文：731 篇
   │  ├─ 提及靶点：840 条
   │  └─ 提及分子：386 条
   ├─ 不相关论文：899 篇（已过滤）
   └─ 处理失败：34 篇
📁 Excel sheets：
   • 靶点库_WS1：840 条记录
   • 分子肽库_WS2：386 条记录
   • 处理失败_需人工检查：34 条
```
- :memo:ckpt_targets.jsonl:抽取信息
- :memo:targets_extracted.xlsx:抽取结果

```bash




```