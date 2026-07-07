#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
青枯病 POC —— 论文摘要批量结构化抽取脚本（DeepSeek 改进版）
=========================================================

功能：
    读取一批论文标题+摘要（CSV），调用 DeepSeek API 逐条做结构化信息抽取，
    自动判断该文献是否涉及「靶点」「分子/肽」，并抽取到对应字段，
    最终输出为一份 Excel（含「靶点库」「分子库」两个 sheet），
    直接对应 POC 文档中 WS-1 / WS-2 的字段要求。

用法：
    export DEEPSEEK_API_KEY="sk-..."
    pip install openai pandas openpyxl --break-system-packages
    
    python batch_abstract_parser_deepseek_improved.py \\
        --input targets_raw.csv \\
        --output targets_extracted.xlsx \\
        --workers 8

可选参数：
    --workers 8          并发线程数（默认 5，可升高到 10）
    --model deepseek-v4-pro  使用的模型（默认 v4-pro，可用 v4-flash 更快但质量稍低）
    --base-url https://api.deepseek.com  API endpoint（可用环境变量 DEEPSEEK_BASE_URL 覆盖）
    --timeout 60         单个请求超时秒数（默认 60s）
    --proxy-port 7890    本地代理端口（如 Clash=7890, V2Ray=10809）
    --resume             从 checkpoint 继续
    --checkpoint file.jsonl  断点文件名（默认 checkpoint.jsonl）
    --temp 0.0           temperature 参数（0=稳定输出，推荐用默认 0）
    --verbose            输出详细日志

改进点：
    1. 线程安全：checkpoint 写入使用线程锁，防止数据交错
    2. 超时控制：API 客户端设置 timeout，防止卡死
    3. 参数优化：temperature=0 保证 JSON 输出稳定
    4. 错误细分：区分 RateLimit / Timeout / JSON 错误，不同处理策略
    5. 统计详细：显示相关/不相关/失败论文的分布
    6. 日志记录：可选 verbose 模式输出详细日志
    7. 环境变量：支持 DEEPSEEK_BASE_URL 和 DEEPSEEK_API_KEY
"""

import argparse
import json
import os
import sys
import time
import re
import threading
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List

import pandas as pd

try:
    import openai
    from openai import APIError, RateLimitError, APIConnectionError, APITimeoutError
except ImportError:
    print("请先安装依赖：pip install openai pandas openpyxl --break-system-packages")
    sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# 日志配置
# ─────────────────────────────────────────────────────────────────────────────

logger = logging.getLogger("deepseek_parser")

# ─────────────────────────────────────────────────────────────────────────────
# 抽取模板：与 POC 文档 WS-1 / WS-2 字段严格对齐
# ─────────────────────────────────────────────────────────────────────────────

EXTRACTION_SYSTEM_PROMPT = """你是一名植物病理学 + 药物化学文献分析助手，专注于青枯病（Ralstonia solanacearum / 青枯雷尔氏菌）致病机理与抗菌分子研究。

你的任务：阅读给定论文的标题与摘要，判断它是否与以下任一主题相关，并按 JSON 格式抽取结构化信息。

【主题范围】
A. 靶点（致病相关或必需基因/蛋白）：如 phc 群体感应系统、PhcA、T3SS（hrp/HrpB）、效应子（RipAA/RipP2等）、EPS 合成、IV型菌毛 PilA、T2SS、铁载体系统，或通用抗菌靶点 FtsZ/GyrB/MurA/FabI、细胞膜等
B. 抗青枯活性分子/肽：吩嗪类（PCA等）、2,4-DAPG、吡咯腈、脂肽（iturin/fengycin/bacillomycin D/surfactin）、精油成分（百里酚/香芹酚/丁香酚）、脂肪酸、黄酮、细菌素、抗菌肽（AMP）等

【输出要求】
只输出一个 JSON 对象，不要任何其他文字、不要 markdown 代码块标记。结构如下：

{
  "relevant": true/false,
  "relevance_reason": "一句话说明为什么相关或不相关",
  "targets": [
    {
      "target_name": "靶点名称",
      "gene_name": "基因名（若有）",
      "function": "功能简述（不超过40字，用自己的话概括，不要照抄原文长句）",
      "essentiality": "essential / virulence-related / unknown",
      "pathogenicity_contribution": "对致病性的贡献简述",
      "druggability_hint": "摘要中是否提及可成药性/已知抑制剂线索，没有则填 unknown",
      "structure_mentioned": "摘要是否提及结构信息(PDB/AlphaFold/晶体结构等)，没有则填 no"
    }
  ],
  "molecules": [
    {
      "molecule_name": "分子/肽名称",
      "activity": "MIC/IC50等活性数据，摘要未提及则填 not reported",
      "target_or_mechanism": "作用靶点或机理简述",
      "mapped_target_names": ["若能从摘要判断该分子作用的靶点，列出规范化靶点名（如 T3SS、phc-QS、FtsZ、细胞膜）；无法判断则填空数组 []"],
      "mapping_evidence": "direct / mechanistic / inferred / unknown —— direct=摘要直接验证分子作用于该靶点；mechanistic=机理已知可映射；inferred=靠类比推断；unknown=机理不明",
      "source": "chemical_synthesis / microbial_natural_product，并注明来源菌种(若有)",
      "smiles_or_sequence": "若摘要中提及SMILES或序列则填写，否则填 not reported",
      "sar_notes": "构效关系要点，没有则填 none"
    }
  ],
  "key_evidence_sentence": "从摘要中概括出的一句最关键证据（用自己的话转述，不超过50字，不要逐字摘抄原文）"
}

若一篇文献同时涉及靶点和分子，targets 和 molecules 数组都要填。
若完全不相关，relevant 填 false，targets 和 molecules 填空数组即可。
所有内容一律使用中文输出（专有名词、基因名、SMILES 保留英文/化学式原文）。
"""

USER_PROMPT_TEMPLATE = """标题：{title}

摘要：{abstract}

请按系统提示的 JSON 格式输出抽取结果。"""


# ─────────────────────────────────────────────────────────────────────────────
# JSON 解析与 API 调用
# ─────────────────────────────────────────────────────────────────────────────

def parse_json_response(text: str) -> Dict:
    """从模型回复中解析 JSON"""
    text = text.strip()
    text = re.sub(r"^```json\s*", "", text)
    text = re.sub(r"^```\s*",     "", text)
    text = re.sub(r"```\s*$",     "", text)
    return json.loads(text)


def call_deepseek_with_retry(client, model: str, title: str, abstract: str,
                              temperature: float = 0.0, max_retries: int = 3) -> Dict:
    """
    调用 DeepSeek API，带智能重试策略。
    
    RateLimit 错误：指数退避（1s, 2s, 4s）
    Timeout 错误：指数退避 + 延长 timeout
    其他错误：快速失败
    """
    last_err = None

    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                max_tokens=2000,
                temperature=temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user",
                     "content": USER_PROMPT_TEMPLATE.format(title=title, abstract=abstract)},
                ],
            )
            raw_text = resp.choices[0].message.content
            return parse_json_response(raw_text)

        except RateLimitError as e:
            # 限流：指数退避
            last_err = f"RateLimit: {e}"
            wait = 2 ** attempt  # 1s → 2s → 4s
            logger.warning(f"  [{attempt+1}/{max_retries}] RateLimit，等待 {wait}s 后重试...")
            time.sleep(wait)

        except APITimeoutError as e:
            # 超时：延长等待并重试
            last_err = f"Timeout: {e}"
            wait = 2 ** (attempt + 1)  # 2s → 4s → 8s
            logger.warning(f"  [{attempt+1}/{max_retries}] Timeout，等待 {wait}s 后重试...")
            time.sleep(wait)

        except json.JSONDecodeError as e:
            # JSON 解析失败：无法重试，直接返回错误
            return {"error": f"JSON解析失败: {e}", "relevant": False, "targets": [], "molecules": []}

        except APIConnectionError as e:
            # 连接错误：可重试
            last_err = f"ConnectionError: {e}"
            wait = 2 ** attempt
            logger.warning(f"  [{attempt+1}/{max_retries}] 连接失败，等待 {wait}s 后重试...")
            time.sleep(wait)

        except APIError as e:
            # 其他 API 错误
            last_err = f"APIError: {e}"
            logger.warning(f"  [{attempt+1}/{max_retries}] API 错误: {e}")
            # 某些 API 错误无法重试（如无效请求），快速返回
            if "invalid" in str(e).lower() or "not found" in str(e).lower():
                return {"error": last_err, "relevant": False, "targets": [], "molecules": []}
            # 其他可能的暂时错误，继续重试
            time.sleep(2 ** attempt)

        except Exception as e:
            # 未知错误：快速失败
            return {"error": f"未知错误: {type(e).__name__}: {e}",
                    "relevant": False, "targets": [], "molecules": []}

    # 所有重试都失败
    return {"error": f"重试 {max_retries} 次仍失败: {last_err}",
            "relevant": False, "targets": [], "molecules": []}


# ─────────────────────────────────────────────────────────────────────────────
# 行处理
# ─────────────────────────────────────────────────────────────────────────────

def process_one_row(client, model: str, row: pd.Series, temperature: float = 0.0) -> Dict:
    """处理单行论文"""
    pmid     = str(row.get("pmid", "")).strip()
    title    = str(row.get("title", "")).strip()
    abstract = str(row.get("abstract", "")).strip()

    if not abstract or abstract.lower() in ("nan", "(无摘要)", ""):
        return {
            "pmid": pmid,
            "title": title,
            "error": "摘要为空，已跳过",
            "relevant": False,
            "targets": [],
            "molecules": [],
        }

    result = call_deepseek_with_retry(client, model, title, abstract, temperature)
    result["pmid"]  = pmid
    result["title"] = title
    return result


# ─────────────────────────────────────────────────────────────────────────────
# 主流程
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="青枯病文献批量结构化抽取（DeepSeek 改进版）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input",      required=True,              help="输入 CSV 路径")
    parser.add_argument("--output",     default="result.xlsx",      help="输出 Excel 路径")
    parser.add_argument("--model",      default="deepseek-v4-pro",  help="模型名称")
    parser.add_argument("--base-url",   default=None,               help="API 端点（默认读 DEEPSEEK_BASE_URL 环境变量）")
    parser.add_argument("--timeout",    type=int, default=60,       help="单个请求超时秒数")
    parser.add_argument("--workers",    type=int, default=8,        help="并发线程数")
    parser.add_argument("--temp",       type=float, default=0.0,    help="Temperature 参数")
    parser.add_argument("--proxy-port", type=int, default=None,     help="本地代理端口")
    parser.add_argument("--checkpoint", default="checkpoint.jsonl", help="断点文件")
    parser.add_argument("--resume",     action="store_true",        help="从断点继续")
    parser.add_argument("--verbose",    action="store_true",        help="详细日志")
    args = parser.parse_args()

    # ── 日志配置 ──────────────────────────────────────────────────────────
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler()],
    )

    # ── API Key ────────────────────────────────────────────────────────────
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("❌ 错误：请设置环境变量 DEEPSEEK_API_KEY")
        print("  PowerShell: $env:DEEPSEEK_API_KEY='sk-...'")
        print("  Linux/Mac:  export DEEPSEEK_API_KEY='sk-...'")
        sys.exit(1)

    base_url = args.base_url or os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

    # ── 创建客户端 ──────────────────────────────────────────────────────────
    client_kwargs = {
        "api_key": api_key,
        "base_url": base_url,
        "timeout": args.timeout,  # 全局超时
    }

    # 代理支持
    if args.proxy_port:
        try:
            import httpx
            proxy_url = f"http://127.0.0.1:{args.proxy_port}"
            logger.info(f"使用本地代理: {proxy_url}")
            client_kwargs["http_client"] = httpx.Client(proxies=proxy_url)
        except ImportError:
            logger.warning("代理需要 httpx 库（pip install httpx），已忽略 --proxy-port")

    client = openai.OpenAI(**client_kwargs)

    # ── 读取输入 CSV ────────────────────────────────────────────────────────
    logger.info(f"读取输入文件: {args.input}")
    df = pd.read_csv(args.input)

    if "pmid" not in df.columns:
        df["pmid"] = [f"row_{i}" for i in range(len(df))]

    for col in ("title", "abstract"):
        if col not in df.columns:
            print(f"❌ 错误：CSV 缺少列 '{col}'，当前列：{list(df.columns)}")
            sys.exit(1)

    logger.info(f"输入共 {len(df)} 条论文记录")

    # ── 断点续跑 ─────────────────────────────────────────────────────────
    done_pmids  = set()
    all_results = []
    checkpoint_path = Path(args.checkpoint)

    if args.resume and checkpoint_path.exists():
        logger.info(f"读取断点文件: {args.checkpoint}")
        with open(checkpoint_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rec = json.loads(line)
                        all_results.append(rec)
                        done_pmids.add(str(rec.get("pmid", "")))
                    except json.JSONDecodeError:
                        logger.warning(f"断点文件行解析失败，已跳过")
        logger.info(f"从断点恢复：已完成 {len(done_pmids)} 条，继续处理剩余 {len(df) - len(done_pmids)} 条")

    rows_to_process = [
        row for _, row in df.iterrows()
        if str(row.get("pmid", "")) not in done_pmids
    ]

    total = len(rows_to_process)
    logger.info(f"待处理 {total} 条，模型 {args.model}，temperature={args.temp}，并发 {args.workers}")

    if total == 0:
        logger.info("全部已处理，直接生成输出")

    # ── 线程安全的 checkpoint 写入 ────────────────────────────────────────
    ckpt_lock = threading.Lock()
    ckpt_file = open(checkpoint_path, "a", encoding="utf-8")

    def safe_write_checkpoint(result: Dict):
        """线程安全地写入 checkpoint"""
        with ckpt_lock:
            ckpt_file.write(json.dumps(result, ensure_ascii=False) + "\n")
            ckpt_file.flush()

    # ── 并发处理 ──────────────────────────────────────────────────────────
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {
                executor.submit(process_one_row, client, args.model, row, args.temp): row
                for row in rows_to_process
            }

            completed = 0
            for future in as_completed(futures):
                try:
                    result = future.result(timeout=args.timeout + 10)
                    all_results.append(result)
                    safe_write_checkpoint(result)
                    completed += 1

                    if completed % 20 == 0 or completed == total:
                        relevant = sum(1 for r in all_results if r.get("relevant"))
                        logger.info(f"进度: {completed}/{total}  (相关: {relevant} 篇)")

                except Exception as e:
                    logger.error(f"处理论文失败: {type(e).__name__}: {e}")
                    completed += 1

    finally:
        ckpt_file.close()

    # ── 汇总统计 ──────────────────────────────────────────────────────────
    relevant_count = sum(1 for r in all_results if r.get("relevant", True))
    irrelevant_count = sum(1 for r in all_results if not r.get("relevant", True))
    error_count = sum(1 for r in all_results if r.get("error"))

    logger.info(f"""
汇总统计：
  相关论文：{relevant_count} 篇
  不相关论文：{irrelevant_count} 篇
  处理失败：{error_count} 篇
""")

    # ── 生成输出 Excel ────────────────────────────────────────────────────
    target_rows   = []
    molecule_rows = []
    error_rows    = []

    for rec in all_results:
        pmid     = rec.get("pmid", "")
        title    = rec.get("title", "")
        evidence = rec.get("key_evidence_sentence", "")

        # 处理失败或不相关
        if rec.get("error") or not rec.get("relevant", True):
            if rec.get("error"):
                error_rows.append({
                    "pmid": pmid,
                    "title": title,
                    "error": rec.get("error"),
                })
            continue

        # 靶点
        for t in rec.get("targets", []) or []:
            target_rows.append({
                "靶点名称":     t.get("target_name"),
                "基因名":       t.get("gene_name"),
                "功能":         t.get("function"),
                "必需性":       t.get("essentiality"),
                "致病贡献":     t.get("pathogenicity_contribution"),
                "可成药性线索": t.get("druggability_hint"),
                "是否提及结构": t.get("structure_mentioned"),
                "关键证据":     evidence,
                "PMID":         pmid,
                "标题":         title,
            })

        # 分子
        for m in rec.get("molecules", []) or []:
            molecule_rows.append({
                "分子/肽名称":    m.get("molecule_name"),
                "活性(MIC/IC50)": m.get("activity"),
                "作用靶点/机理":  m.get("target_or_mechanism"),
                "映射靶点名":     "; ".join(m.get("mapped_target_names", []) or []),
                "映射证据强度":   m.get("mapping_evidence", "unknown"),
                "来源":           m.get("source"),
                "SMILES/序列":    m.get("smiles_or_sequence"),
                "SAR要点":        m.get("sar_notes"),
                "关键证据":       evidence,
                "PMID":           pmid,
                "标题":           title,
            })

    target_df   = pd.DataFrame(target_rows)
    molecule_df = pd.DataFrame(molecule_rows)
    error_df    = pd.DataFrame(error_rows)

    # 写 Excel
    logger.info(f"生成输出 Excel: {args.output}")
    with pd.ExcelWriter(args.output, engine="openpyxl") as writer:
        (target_df if not target_df.empty else pd.DataFrame(columns=["无结果"])).to_excel(
            writer, sheet_name="靶点库_WS1", index=False
        )
        (molecule_df if not molecule_df.empty else pd.DataFrame(columns=["无结果"])).to_excel(
            writer, sheet_name="分子肽库_WS2", index=False
        )
        if not error_df.empty:
            error_df.to_excel(writer, sheet_name="处理失败_需人工检查", index=False)

    # 最终报告
    print(f"""
{'='*70}
✅ 处理完成！
{'='*70}

输出文件：{args.output}

📊 最终统计：
   总处理：{len(all_results)} 篇
   ├─ 相关论文：{relevant_count} 篇
   │  ├─ 提及靶点：{len(target_df)} 条
   │  └─ 提及分子：{len(molecule_df)} 条
   ├─ 不相关论文：{irrelevant_count} 篇（已过滤）
   └─ 处理失败：{error_count} 篇

📁 Excel sheets：
   • 靶点库_WS1：{len(target_df)} 条记录
   • 分子肽库_WS2：{len(molecule_df)} 条记录
   • 处理失败_需人工检查：{len(error_df) if not error_df.empty else 0} 条

💾 断点文件：{args.checkpoint}
   （下次运行 --resume 可从此处继续）

{'='*70}
""")


if __name__ == "__main__":
    main()