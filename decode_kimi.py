import urllib.request
import re
import sys
import base64

sys.stdout.reconfigure(encoding='utf-8')

# 注意: JS Bundle 的 hash 值（如 CLt8SqXz）是 Vite 的 content hash，每次部署会变。
# 需要先从 HTML 页面中获取当前的 JS 文件名：
#   curl -sL "https://slides.kimi.link/neo-ppt/share/<share_id>" | grep -oP 'kimi-[A-Za-z0-9]+\.js'
JS_BUNDLE_URL = 'https://statics.moonshot.cn/neo-design/assets/kimi-<hash>.js'

req = urllib.request.Request(
    JS_BUNDLE_URL,
    headers={'Referer': 'https://slides.kimi.link/'}
)
content = urllib.request.urlopen(req).read().decode('utf-8', errors='ignore')

# Find Ar definition - R() wraps base64 in backtick strings
idx = content.find('Ar=R(')
if idx >= 0:
    # Find the backtick string
    start = content.find('`', idx) + 1
    end = content.find('`', start)
    b64 = content[start:end]
    print(f'Base64 length: {len(b64)}')
    print(f'First 100 chars: {b64[:100]}')
    try:
        decoded = base64.b64decode(b64)
        proto_text = decoded.decode('utf-8', errors='replace')
        print('\n=== Decoded Proto (Ar) ===')
        print(proto_text)
    except Exception as e:
        print(f'Decode error: {e}')
        # Try URL-safe base64
        try:
            decoded = base64.urlsafe_b64decode(b64 + '==')
            print('URL-safe decode worked:')
            print(decoded.decode('utf-8', errors='replace'))
        except:
            pass

# Also find the 'R' function to understand how it works
print('\n=== Looking for R function definition ===')
for m in re.finditer(r'function R\(|R=\(|R=function', content):
    idx = m.start()
    print(f'R at {idx}: {content[idx:idx+200]}')
    break

# Now find the rr function more closely
print('\n=== rr function ===')
for m in re.finditer(r'function rr\(|rr=\(|rr=function', content):
    idx = m.start()
    print(f'rr at {idx}: {content[idx:idx+200]}')
    break
