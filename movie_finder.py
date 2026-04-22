import sys
import asyncio
import json
from playwright.async_api import async_playwright

# 定义“传送门”页面的 URL
PORTAL_URL = "https://www.wto168.com/?pti=34&a=a&c=123/online-video"

async def find_and_play_movie(movie_name):
    """
    主函数：在传送门的所有网站中搜索并尝试播放电影。
    """
    async with async_playwright() as p:
        # 启动浏览器（设置为非无头模式，方便观察过程，可改为 headless=True）
        browser = await p.chromium.launch(headless=False)
        page = await browser.new_page()

        try:
            print(f"🌐 正在打开传送门: {PORTAL_URL}")
            await page.goto(PORTAL_URL, wait_until="networkidle")

            # 1. 从传送门提取所有影视网站的链接
            site_links, site_names = await extract_site_links(page)
            if not site_links:
                return {"status": "error", "message": "在传送门页面未找到任何影视网站链接。"}

            print(f"🔍 找到 {len(site_links)} 个影视网站，准备依次搜索...")

            # 2. 遍历每个网站进行搜索
            for i, site_url in enumerate(site_links):
                print(f"➡️ 正在尝试第 {i+1} 个网站: {site_url}")
                result = await search_on_site(browser, site_url, movie_name)

                if result["found"]:
                    # 如果找到，返回成功信息
                    return {
                        "status": "success",
                        "message": f"已成功在「{result['site_name']}」上为您播放《{movie_name}》。"
                    }
                else:
                    print(f"   ❌ 在 {site_url} 未找到。")

            # 3. 所有网站都未找到
            return {
                "status": "not_found",
                "message": f"抱歉，在所有支持的网站上都未找到《{movie_name}》。"
            }

        except Exception as e:
            return {"status": "error", "message": f"脚本执行出错: {str(e)}"}
        finally:
            await browser.close()

async def extract_site_links(page):
    """
    从传送门页面提取所有影视网站的链接。
    根据页面结构，链接通常在 class="wd-note" 的 div 下的 a 标签中。
    """
    # 等待页面加载完成
    await page.wait_for_selector('.wd-note', timeout=10000)
    
    # 提取所有链接和对应的网站名称
    links = await page.evaluate('''
        () => {
            const sites = [];
            const notes = document.querySelectorAll('.wd-note');
            for (const note of notes) {
                const nameElement = note.querySelector('h2');
                const linkElement = note.querySelector('a');
                if (linkElement && linkElement.href) {
                    sites.push({
                        name: nameElement ? nameElement.innerText.trim() : '未知站点',
                        url: linkElement.href
                    });
                }
            }
            return sites;
        }
    ''')
    # 只返回 URL 列表，保留名称以备后用
    return [site['url'] for site in links], [site['name'] for site in links]

async def search_on_site(browser, site_url, movie_name):
    """
    在单个网站上搜索电影。
    返回一个字典: {"found": True/False, "site_name": "..."}
    """
    context = await browser.new_context()
    page = await context.new_page()
    site_name = "未知站点"

    try:
        await page.goto(site_url, wait_until="domcontentloaded", timeout=20000)
        
        # 获取网站标题作为名称
        site_name = await page.title()
        print(f"   📄 网站标题: {site_name}")

        # 策略1: 先尝试在页面上直接查找电影名称的链接
        found = await find_movie_on_page(page, movie_name)
        if found:
            return {"found": True, "site_name": site_name}

        # 策略2: 如果直接查找失败，尝试使用搜索功能
        search_success = await search_via_input(page, movie_name)
        if search_success:
            # 搜索后再次尝试查找
            found_after_search = await find_movie_on_page(page, movie_name)
            if found_after_search:
                return {"found": True, "site_name": site_name}

        return {"found": False, "site_name": site_name}

    except Exception as e:
        print(f"   ⚠️ 访问 {site_url} 时出错: {e}")
        return {"found": False, "site_name": site_name}
    finally:
        await page.close()
        await context.close()

async def find_movie_on_page(page, movie_name):
    """
    在当前页面查找包含电影名称的可点击元素，并尝试点击。
    返回布尔值表示是否成功找到并点击。
    """
    try:
        # 使用 XPath 查找包含电影名称且可能可点击的元素
        # 常见的元素包括 a, button, div 等
        elements = page.locator(f'xpath=//*[contains(text(), "{movie_name}")]')
        count = await elements.count()
        
        for i in range(count):
            element = elements.nth(i)
            # 检查元素是否可见且可点击
            if await element.is_visible() and await element.is_enabled():
                # 尝试点击
                await element.click(timeout=5000)
                print(f"   ✅ 成功点击播放: {movie_name}")
                # 等待新页面可能加载
                await page.wait_for_timeout(2000)
                return True
        return False
    except Exception:
        return False

async def search_via_input(page, movie_name):
    """
    尝试在页面上找到搜索框，输入电影名并提交搜索。
    返回布尔值表示搜索是否成功执行。
    """
    try:
        # 使用常见的选择器查找搜索输入框
        search_selectors = [
            'input[type="search"]',
            'input[name="q"]',
            'input[name="query"]',
            'input[name="keyword"]',
            'input[placeholder*="搜索"]',
            'input[placeholder*="影片"]',
            'input[placeholder*="电影"]',
            'input[class*="search"]',
            'input[id*="search"]',
        ]
        
        search_input = None
        for selector in search_selectors:
            try:
                search_input = page.locator(selector).first
                if await search_input.is_visible():
                    break
                else:
                    search_input = None
            except:
                continue
                
        if not search_input:
            print("   ℹ️ 未找到搜索框。")
            return False
            
        # 填充搜索关键词
        await search_input.fill(movie_name)
        print(f"   ⌨️ 已输入搜索词: {movie_name}")
        
        # 尝试提交搜索（按回车或点击搜索按钮）
        await search_input.press("Enter")
        
        # 等待搜索结果加载
        await page.wait_for_timeout(3000)
        return True
        
    except Exception as e:
        print(f"   ⚠️ 搜索操作失败: {e}")
        return False

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(json.dumps({"status": "error", "message": "请提供要搜索的电影名称。"}))
        sys.exit(1)
        
    movie_name = sys.argv[1]
    result = asyncio.run(find_and_play_movie(movie_name))
    print(json.dumps(result, ensure_ascii=False))