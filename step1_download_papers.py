#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第二步：从 PubMed 批量下载论文（标题 + 摘要 + PMID）
=====================================================

核心概念讲解：
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

【PubMed Entrez API 工作流】

1️⃣ esearch（搜索）
   输入：搜索语句（如 "Ralstonia solanacearum AND virulence"）
   输出：匹配的 PMID 列表 + 总数量
   
2️⃣ efetch（取回）
   输入：PMID 列表
   输出：这些论文的详细信息（标题、摘要、作者等）
   
这两步必须分开，因为 API 有限制：
   - esearch 最多返回 10,000 个结果
   - efetch 单次最多取回 10,000 条记录
   
所以策略是：
   【大规模】(>10k 篇) → 用 retstart/retmax 分页爬
   【中等规模】(1k-10k) → 一次请求完成
   【小规模】(<1k) → 直接爬

【代码结构】
   
   def search_pmids(query):
       # 第一步：问 PubMed "有多少篇论文匹配这个 query"
       # 返回：PMID 列表
       
   def fetch_papers(pmid_list):
       # 第二步："给我这些 PMID 对应论文的标题和摘要"
       # 返回：DataFrame (pmid | title | abstract)
       
   def main():
       # 第三步：整合流程 + 分页处理 + 错误恢复 + 保存 CSV

使用：
    pip install requests pandas --break-system-packages
    python step1_download_papers.py --query "Ralstonia solanacearum AND virulence" --output papers.csv

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

import argparse
import requests
import xml.etree.ElementTree as ET
import time
import csv
from typing import List, Dict, Tuple
from pathlib import Path
import sys

import pandas as pd

ENTREZ_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
ENTREZ_EMAIL = "user@example.com"  # PubMed 要求填，但不校验有效性

# API 限制：官方推荐最多 100,000 条/天，间隔 0.5 秒/请求
MAX_PAPERS = 5000  # POC 阶段足够了
BATCH_SIZE = 100  # efetch 一次取多少条（200 以内较稳定）
REQUEST_DELAY = 0.5  # 秒，尊重服务器


# ═══════════════════════════════════════════════════════════════════════════
# 步骤 1️⃣  搜索（获取 PMID 列表）
# ═══════════════════════════════════════════════════════════════════════════

def search_pubmed(query: str, max_results: int = MAX_PAPERS) -> Tuple[List[str], int]:
    """
    调用 esearch 查找 PMID
    
    实现细节：
    - 如果结果数 > 10k，则分页请求
    - 返回 PMID 列表（去重）
    
    Args:
        query: PubMed 搜索语句
        max_results: 最多下载多少条
        
    Returns:
        (pmid_list, total_count)
    """
    print(f"\n[1/3 搜索] 查询: {query[:60]}...")
    
    pmid_list = []
    total_count = 0
    retstart = 0
    
    while retstart < max_results:
        try:
            params = {
                "db": "pubmed",
                "term": query,
                "retstart": retstart,
                "retmax": min(10000, max_results - retstart),
                "tool": "poc",
                "email": ENTREZ_EMAIL,
            }
            
            resp = requests.get(f"{ENTREZ_BASE}/esearch.fcgi", params=params, timeout=15)
            resp.raise_for_status()

            # esearch 返回 XML，解析 <Count> 和 <Id> 列表
            root = ET.fromstring(resp.text)
            total_count = int(root.findtext("Count", default="0"))
            new_pmids = [id_tag.text for id_tag in root.findall(".//Id")]
            
            if not new_pmids:
                print(f"  搜索返回 0 条新结果，停止")
                break
            
            pmid_list.extend(new_pmids)
            print(f"  [第 {retstart // 100000 + 1} 轮] 已获取 {len(pmid_list)}/{min(total_count, max_results)} PMID")
            
            if len(new_pmids) < 100000:
                # API 返回少于预期，说明没有更多结果了
                break
            
            retstart += 100000
            time.sleep(REQUEST_DELAY)
            
        except Exception as e:
            print(f"  ✗ 搜索失败: {e}")
            break
    
    # 去重
    pmid_list = list(set(pmid_list))[:max_results]
    
    print(f"✓ 搜索完成: 找到 {total_count} 篇论文，本次将下载 {len(pmid_list)} 篇")
    return pmid_list, total_count


# ═══════════════════════════════════════════════════════════════════════════
# 步骤 2️⃣  取回（获取论文详情）
# ═══════════════════════════════════════════════════════════════════════════

def fetch_papers(pmid_list: List[str], batch_size: int = BATCH_SIZE) -> pd.DataFrame:
    """
    调用 efetch 获取论文标题、摘要、发表年份等
    
    实现细节：
    - 分批请求（efetch 一次最多 10k，但建议 <= 200）
    - 解析 XML/JSON 响应，提取关键字段
    - 自动处理"无摘要"的情况
    
    Args:
        pmid_list: PMID 列表
        batch_size: 每批请求多少条
        
    Returns:
        DataFrame: pmid | title | abstract | year | authors_count
    """
    print(f"\n[2/3 下载] 准备批量获取论文详情...")
    
    papers = []
    total_batches = (len(pmid_list) + batch_size - 1) // batch_size
    
    for batch_idx in range(total_batches):
        start_idx = batch_idx * batch_size
        end_idx = min(start_idx + batch_size, len(pmid_list))
        batch_pmids = pmid_list[start_idx:end_idx]
        
        try:
            params = {
                "db": "pubmed",
                "id": ",".join(batch_pmids),
                "rettype": "abstract",
                "retmode": "xml",
                "tool": "poc",
                "email": ENTREZ_EMAIL,
            }
            
            resp = requests.get(f"{ENTREZ_BASE}/efetch.fcgi", params=params, timeout=30)
            resp.raise_for_status()

            # efetch 返回 XML，手动解析每篇论文的字段
            root = ET.fromstring(resp.text)
            for article in root.findall(".//PubmedArticle"):
                # PMID
                pmid = article.findtext(".//PMID", default="")

                # 标题（去掉内嵌 HTML 标签的文字）
                title_el = article.find(".//ArticleTitle")
                title = "".join(title_el.itertext()) if title_el is not None else ""

                # 摘要（可能分多段，拼成一段）
                abstract_texts = article.findall(".//AbstractText")
                abstract = " ".join("".join(el.itertext()) for el in abstract_texts)

                # 年份（优先取 PubDate/Year，否则取 MedlineDate 前4字符）
                year = article.findtext(".//PubDate/Year", default="")
                if not year:
                    medline_date = article.findtext(".//PubDate/MedlineDate", default="")
                    year = medline_date[:4] if medline_date else ""

                # 作者数量
                authors_count = len(article.findall(".//Author"))

                papers.append({
                    "pmid": pmid,
                    "title": title,
                    "abstract": abstract if abstract else "(无摘要)",
                    "year": year,
                    "authors_count": authors_count,
                })
            
            print(f"  [第 {batch_idx + 1}/{total_batches} 批] 下载了 {len(papers)} 篇论文")
            time.sleep(REQUEST_DELAY)
            
        except Exception as e:
            print(f"  ✗ 批次 {batch_idx + 1} 失败: {e}")
            continue
    
    df = pd.DataFrame(papers)
    print(f"✓ 下载完成: {len(df)} 篇论文")
    return df


# ═══════════════════════════════════════════════════════════════════════════
# 步骤 3️⃣  质量检查 + 保存
# ═══════════════════════════════════════════════════════════════════════════

def validate_and_save(df: pd.DataFrame, output_file: str):
    """
    数据质量检查 + 保存为 CSV
    
    检查项：
    - 是否有 pmid / title / abstract 三个必需字段
    - 是否有重复 pmid
    - 摘要长度是否合理
    """
    print(f"\n[3/3 验证] 进行数据质量检查...")
    
    # 检查必需列
    required_cols = {"pmid", "title", "abstract"}
    if not required_cols.issubset(df.columns):
        print(f"  ✗ 缺少必需列: {required_cols - set(df.columns)}")
        return False
    
    # 检查重复
    duplicates = df.duplicated(subset=["pmid"]).sum()
    if duplicates > 0:
        print(f"  ⚠ 发现 {duplicates} 个重复 PMID，已去重")
        df = df.drop_duplicates(subset=["pmid"])
    
    # 检查缺失
    missing_abstract = (df["abstract"] == "(无摘要)").sum()
    missing_title = df["title"].isna().sum()
    print(f"  ℹ 无摘要论文: {missing_abstract} 篇（不影响）")
    print(f"  ℹ 无标题论文: {missing_title} 篇（这会有问题）")
    
    if missing_title > 0:
        df = df.dropna(subset=["title"])
        print(f"  ⚠ 已删除无标题论文，剩余 {len(df)} 篇")
    
    # 统计信息
    print()
    print(f"  📊 统计:")
    print(f"     - 总论文数: {len(df)}")
    print(f"     - 跨越年份: {df['year'].min()} - {df['year'].max()}")
    print(f"     - 平均摘要长度: {df['abstract'].str.len().mean():.0f} 字符")
    print(f"     - 平均作者数: {df['authors_count'].mean():.1f}")
    
    # 保存
    df.to_csv(output_file, index=False, encoding="utf-8")
    print()
    print(f"✓ 保存成功: {output_file}")
    print(f"   可以用下面命令查看:")
    print(f"   $ head -20 {output_file}")
    return True


# ═══════════════════════════════════════════════════════════════════════════
# 主函数
# ═══════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="从 PubMed 批量下载论文（标题 + 摘要）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  # 下载青枯病 + 靶点相关论文
  python step1_download_papers.py \\
    --query "Ralstonia solanacearum AND (virulence OR pathogenicity)" \\
    --output ralstonia_virulence.csv

  # 下载青枯病 + 防控相关论文  
  python step1_download_papers.py \\
    --query "Ralstonia solanacearum AND (biocontrol OR antimicrobial)" \\
    --output ralstonia_biocontrol.csv \\
    --max 3000
        """,
    )
    
    parser.add_argument(
        "--query",
        required=True,
        help='PubMed 搜索语句（用引号包含），如 "Ralstonia solanacearum AND virulence"',
    )
    parser.add_argument(
        "--output",
        default="papers.csv",
        help="输出 CSV 文件名（默认: papers.csv）",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=MAX_PAPERS,
        help=f"最多下载多少篇（默认: {MAX_PAPERS}，避免太耗时）",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=BATCH_SIZE,
        help=f"每批请求多少条（默认: {BATCH_SIZE}，不建议改）",
    )
    
    args = parser.parse_args()
    
    print()
    print("╔" + "═" * 68 + "╗")
    print("║  PubMed 论文批量下载器 (Entrez API)                              ║")
    print("╚" + "═" * 68 + "╝")
    
    # 三步走
    pmid_list, total_count = search_pubmed(args.query, args.max)
    
    if not pmid_list:
        print("\n✗ 没有找到匹配的论文，请检查搜索语句")
        sys.exit(1)
    
    df = fetch_papers(pmid_list, args.batch_size)
    
    if not validate_and_save(df, args.output):
        print("\n✗ 数据验证失败")
        sys.exit(1)
    
    print()
    print("=" * 70)
    print("下一步：")
    print("=" * 70)
    print(f"  1. 用编辑器或 Excel 打开 {args.output}，浏览一下数据")
    print(f"     确认标题/摘要看起来都是相关的（不是垃圾数据）")
    print()
    print(f"  2. 用前面的 batch_abstract_parser.py 对这些论文做结构化抽取：")
    print(f"     python batch_abstract_parser.py --input {args.output} --output extracted.xlsx")
    print()


if __name__ == "__main__":
    main()