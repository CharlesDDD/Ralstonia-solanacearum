# 靶点库原料（~1630篇）
```bash
python step1_download_papers.py --query "Ralstonia solanacearum AND (virulence OR pathogenicity OR virulence factor)" --output targets_raw.csv --max 1630
```


# 分子库原料（~774篇）
```bash
python step1_download_papers.py --query "Ralstonia solanacearum AND (antimicrobial OR biocontrol OR inhibit)" --output molecules_raw.csv --max 774
```

```bash
╔════════════════════════════════════════════════════════════════════╗
║  PubMed 论文批量下载器 (Entrez API)                              ║
╚════════════════════════════════════════════════════════════════════╝

[1/3 搜索] 查询: Ralstonia solanacearum AND (virulence OR pathogenicity OR vi...
  [第 1 轮] 已获取 1630/1630 PMID
✓ 搜索完成: 找到 1631 篇论文，本次将下载 1630 篇

[2/3 下载] 准备批量获取论文详情...
  [第 1/17 批] 下载了 100 篇论文
  [第 2/17 批] 下载了 200 篇论文
  [第 3/17 批] 下载了 300 篇论文
  [第 4/17 批] 下载了 400 篇论文
  [第 5/17 批] 下载了 500 篇论文
  [第 6/17 批] 下载了 600 篇论文
  [第 7/17 批] 下载了 700 篇论文
  [第 8/17 批] 下载了 800 篇论文
  [第 9/17 批] 下载了 900 篇论文
  [第 10/17 批] 下载了 1000 篇论文
  [第 11/17 批] 下载了 1100 篇论文
  [第 12/17 批] 下载了 1200 篇论文
  [第 13/17 批] 下载了 1300 篇论文
  [第 14/17 批] 下载了 1400 篇论文
  [第 15/17 批] 下载了 1500 篇论文
  [第 16/17 批] 下载了 1600 篇论文
  [第 17/17 批] 下载了 1630 篇论文
✓ 下载完成: 1630 篇论文

[3/3 验证] 进行数据质量检查...
  ℹ 无摘要论文: 9 篇（不影响）
  ℹ 无标题论文: 0 篇（这会有问题）

  📊 统计:
     - 总论文数: 1630
     - 跨越年份: 1993 - 2026
     - 平均摘要长度: 1544 字符
     - 平均作者数: 6.9

✓ 保存成功: targets_raw.csv
   可以用下面命令查看:
   $ head -20 targets_raw.csv

======================================================================
下一步：
======================================================================
  1. 用编辑器或 Excel 打开 targets_raw.csv，浏览一下数据
     确认标题/摘要看起来都是相关的（不是垃圾数据）

  2. 用前面的 batch_abstract_parser.py 对这些论文做结构化抽取：
     python batch_abstract_parser.py --input targets_raw.csv --output extracted.xlsx

 
(pytorch_env) PS D:\OneDrive\桌面\Ralstonia solanacearum\llm_literature_search> python step1_download_papers.py --query "Ralstonia solanacearum AND (antimicrobial OR biocontrol OR inhibit)" --output molecules_raw.csv --max 774

╔════════════════════════════════════════════════════════════════════╗
║  PubMed 论文批量下载器 (Entrez API)                              ║
╚════════════════════════════════════════════════════════════════════╝

[1/3 搜索] 查询: Ralstonia solanacearum AND (antimicrobial OR biocontrol OR i...
  [第 1 轮] 已获取 774/774 PMID
✓ 搜索完成: 找到 775 篇论文，本次将下载 774 篇

[2/3 下载] 准备批量获取论文详情...
  [第 1/8 批] 下载了 100 篇论文
  [第 2/8 批] 下载了 200 篇论文
  [第 3/8 批] 下载了 300 篇论文
  [第 4/8 批] 下载了 400 篇论文
  [第 5/8 批] 下载了 500 篇论文
  [第 6/8 批] 下载了 600 篇论文
  [第 7/8 批] 下载了 700 篇论文
  [第 8/8 批] 下载了 774 篇论文
✓ 下载完成: 774 篇论文

[3/3 验证] 进行数据质量检查...
  ℹ 无摘要论文: 2 篇（不影响）
  ℹ 无标题论文: 0 篇（这会有问题）

  📊 统计:
     - 总论文数: 774
     - 跨越年份: 1997 - 2026
     - 平均摘要长度: 1543 字符
     - 平均作者数: 7.2

✓ 保存成功: molecules_raw.csv
   可以用下面命令查看:
   $ head -20 molecules_raw.csv

======================================================================
下一步：
======================================================================
  1. 用编辑器或 Excel 打开 molecules_raw.csv，浏览一下数据
     确认标题/摘要看起来都是相关的（不是垃圾数据）

  2. 用前面的 batch_abstract_parser.py 对这些论文做结构化抽取：
     python batch_abstract_parser.py --input molecules_raw.csv --output extracted.xlsx

```


```bash
# 分子
# 运行
python batch_abstract_parser_deepseek1.py --input molecules_raw.csv --output molecules_extracted_v4_pro.xlsx --checkpoint ckpt_molecules_v4_pro.jsonl
# 日志

# 断点续+--resume
python batch_abstract_parser_deepseek.py --input molecules_raw.csv --output molecules_extracted.xlsx --checkpoint ckpt_molecules.jsonl --resume

# 靶点
# 运行
python batch_abstract_parser_deepseek1.py --input targets_raw.csv --output targets_extracted.xlsx --checkpoint ckpt_targets.jsonl
# 日志
python batch_abstract_parser_deepseek1.py --input targets_raw.csv --verbose

# 测试5篇
python -c "import pandas as pd; pd.read_csv('molecules_raw.csv').head(5).to_csv('test_5.csv', index=False)"
python batch_abstract_parser_deepseek.py --input test_5.csv --output test_5.xlsx --checkpoint ckpt_test.jsonl
```

```bash
# 分子结果
共 774 条，待处理 774 条，并发数 5
  进度: 10/774
  进度: 20/774
  进度: 30/774
  进度: 40/774
  进度: 50/774
  进度: 60/774
  进度: 70/774
  进度: 80/774
  进度: 90/774
  进度: 100/774
  进度: 110/774
  进度: 120/774
  进度: 130/774
  进度: 140/774
  进度: 150/774
  进度: 160/774
  进度: 170/774
  进度: 180/774
  进度: 190/774
  进度: 200/774
  进度: 210/774
  进度: 220/774
  进度: 230/774
  进度: 240/774
  进度: 250/774
  进度: 260/774
  进度: 270/774
  进度: 280/774
  进度: 290/774
  进度: 300/774
  进度: 310/774
  进度: 320/774
  进度: 330/774
  进度: 340/774
  进度: 350/774
  进度: 360/774
  进度: 370/774
  进度: 380/774
  进度: 390/774
  进度: 400/774
  进度: 410/774
  进度: 420/774
  进度: 430/774
  进度: 440/774
  进度: 450/774
  进度: 460/774
  进度: 470/774
  进度: 480/774
  进度: 490/774
  进度: 500/774
  进度: 510/774
  进度: 520/774
  进度: 530/774
  进度: 540/774
  进度: 550/774
  进度: 560/774
  进度: 570/774
  进度: 580/774
  进度: 590/774
  进度: 600/774
  进度: 610/774
  进度: 620/774
  进度: 630/774
  进度: 640/774
  进度: 650/774
  进度: 660/774
  进度: 670/774
  进度: 680/774
  进度: 690/774
  进度: 700/774
  进度: 710/774
  进度: 720/774
  进度: 730/774
  进度: 740/774
  进度: 750/774
  进度: 760/774
  进度: 770/774
  进度: 774/774

完成！输出文件：molecules_extracted.xlsx
  靶点记录: 219 条
  分子/肽记录: 460 条
  处理失败: 2 条（见 Excel 中的失败sheet）

```