'''
功能：看一下有多少篇相关的文献
'''
import requests
import time
import os
import xml.etree.ElementTree as ET
from typing import List, Dict

# PubMed Entrez API 端点
ENTREZ_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
ENTREZ_EMAIL = "hencedang@gmail.com"  # 必须填（PubMed 要求）

# 代理设置：如果你在用 Clash / V2Ray 等代理工具，把端口填在这里
# 常见默认端口：Clash=7890, V2Ray=10809, 不用代理就填 None
PROXY_PORT = None  # 例如改成 7890

def get_proxies():
    if PROXY_PORT:
        proxy = f"http://127.0.0.1:{PROXY_PORT}"
        return {"http": proxy, "https": proxy}
    # 也读环境变量（系统代理）
    http_proxy = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    if http_proxy:
        return {"http": http_proxy, "https": http_proxy}
    return None


def estimate_search_scope(search_query: str) -> Dict:
    """
    不下载全部数据，只查一下有多少条结果。
    
    注意：esearch 返回的是 XML，不是 JSON。
    用 xml.etree.ElementTree 解析，找 <Count> 标签。
    """
    params = {
        "db": "pubmed",
        "term": search_query,
        "tool": "scout",
        "email": ENTREZ_EMAIL,
    }
    
    try:
        resp = requests.get(
            f"{ENTREZ_BASE}/esearch.fcgi",
            params=params,
            timeout=15,
            proxies=get_proxies(),
        )
        resp.raise_for_status()
        
        if not resp.text.strip():
            return {"query": search_query, "error": "服务器返回空响应", "status": "failed"}
        
        # 解析 XML，找 <Count> 标签
        root = ET.fromstring(resp.text)
        count_tag = root.find("Count")
        if count_tag is None:
            return {"query": search_query, "error": "XML 里没有找到 <Count> 标签", "status": "failed"}
        
        count = int(count_tag.text)
        return {"query": search_query, "count": count, "status": "success"}
    except requests.exceptions.ConnectionError:
        return {"query": search_query, "error": "连接失败", "status": "failed"}
    except requests.exceptions.Timeout:
        return {"query": search_query, "error": "请求超时", "status": "failed"}
    except Exception as e:
        return {"query": search_query, "error": str(e), "status": "failed"}


def main():
    print("=" * 70)
    print("PubMed 青枯病文献规模侦察")
    print("=" * 70)
    print()
    
    # 不同的搜索策略，看数量分布
    search_queries = [
        # 基础搜索
        ("青枯病", "青枯病 OR 青枯 OR Ralstonia solanacearum"),
        
        # 聚焦靶点相关
        ("靶点方向", "Ralstonia solanacearum AND (virulence OR pathogenicity OR virulence factor)"),
        ("群体感应", "Ralstonia solanacearum AND (quorum sensing OR phc OR PhcA)"),
        ("T3SS相关", "Ralstonia solanacearum AND (T3SS OR type III secretion OR hrp)"),
        ("EPS相关", "Ralstonia solanacearum AND (exopolysaccharide OR EPS)"),
        
        # 聚焦分子/防控相关
        ("抗菌分子", "Ralstonia solanacearum AND (antimicrobial OR biocontrol OR inhibit)"),
        ("脂肽", "Ralstonia solanacearum AND (lipopeptide OR surfactin OR iturin OR fengycin)"),
        ("精油", "Ralstonia solanacearum AND (essential oil OR thymol OR cinnamaldehyde)"),
        ("抗菌肽", "Ralstonia solanacearum AND (antimicrobial peptide OR AMP)"),
        
        # 宽泛合成
        ("植物病原菌靶点", "bacterial pathogen AND (virulence factor OR therapeutic target) AND structure"),
    ]
    
    results = []
    print("正在查询... (可能需要几秒)")
    print()
    
    for label, query in search_queries:
        print(f"  [{label}]", end=" ", flush=True)
        result = estimate_search_scope(query)
        results.append(result)
        
        if result["status"] == "success":
            print(f"✓ {result['count']} 条")
        else:
            print(f"✗ 失败：{result['error']}")
        
        time.sleep(0.5)  # 不要频繁轰炸服务器
    
    print()
    print("=" * 70)
    print("总结与分析")
    print("=" * 70)
    
    # 统计
    successful = [r for r in results if r["status"] == "success"]
    if successful:
        total = sum(r["count"] for r in successful)
        print(f"成功查询: {len(successful)} 个搜索策略")
        print(f"总论文数（去重前估算）: ~{total} 条")
        print()
        
        # 排序
        successful_sorted = sorted(successful, key=lambda x: x["count"], reverse=True)
        print("按规模排序：")
        for r in successful_sorted:
            pct = 100 * r["count"] / max([x["count"] for x in successful])
            bar = "█" * int(pct / 5)
            print(f"  {r['count']:5d} [{bar:20s}] {r['query'][:100]}")
        print()
    
    # 如果全部失败，给出网络诊断提示
    if not successful:
        print("⚠ 所有请求都失败了，最可能的原因是网络问题。")
        print()
        print("请在浏览器里打开下面这个地址，看能否看到 JSON 数据：")
        print("  https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term=Ralstonia+solanacearum&rettype=json&retmax=3")
        print()
        print("如果浏览器也打不开 → 需要挂代理")
        print("如果浏览器能打开  → 告诉我，我来排查代码问题")
        return

    total = sum(r["count"] for r in successful)

    # 给出建议
    print("建议方案：")
    print()
    if total > 10000:
        print(f"  【大规模】>10k 篇论文")
        print(f"  → 搜索范围太宽，建议分层过滤：")
        print(f"     • 只要近 3-5 年的新论文（更相关）")
        print(f"     • 只要有摘要的论文（节省处理）")
        print(f"     • 按小类别分批爬（靶点/分子/防控 各自爬）")
    elif total > 1000:
        print(f"  【中等规模】1k-10k 篇论文")
        print(f"  → 可以一次爬完，建议：")
        print(f"     • 用 PubMed Entrez API 直接下载（无需爬虫）")
        print(f"     • 分 2-3 批请求（避免超时）")
    else:
        print(f"  【小规模】<1k 篇论文")
        print(f"  → 一次搞定，可以手动精选或全爬")
    
    print()
    print("=" * 70)
    print("下一步：")
    print("=" * 70)
    print("  1. 确认上面搜索策略里哪个范围最合适（通常是『青枯病+靶点』或『青枯病+防控』）")
    print("  2. 我会给你完整爬虫脚本，按批下载论文的 title/abstract/pmid")
    print("  3. 爬完验证数据完整性")
    print("  4. 再才是用前面的结构化抽取脚本处理这些数据")
    print()


if __name__ == "__main__":
    main()