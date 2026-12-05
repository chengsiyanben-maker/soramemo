import os, sys, re, json
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.abspath(os.path.join(HERE,'..','..')); APP=os.path.join(ROOT,'ios-app')
# iPhone 版の Bundle ID とチーム（12/5 store-ready・11時25分の取り消しで jp.soramemo.app に戻した）
#   1 capacitor.config.json の appId が jp.soramemo.app
#   2 Xcode の PRODUCT_BUNDLE_IDENTIFIER が Debug と Release の両方で jp.soramemo.app（取り消した jp.soramemo.ios は残らない）
#   3 DEVELOPMENT_TEAM が Debug と Release の両方で旅そらのチーム 757VRR7VZP
#   4 Info.plist の CFBundleIdentifier は Xcode の値をそのまま使う
#   5 README の手順に jp.soramemo.app とチーム 757VRR7VZP が書いてある
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
cfg = json.load(open(os.path.join(APP,'capacitor.config.json'), encoding='utf-8'))
check('1 appId が jp.soramemo.app', cfg.get('appId') == 'jp.soramemo.app', cfg.get('appId'))
pbx = open(os.path.join(APP,'ios','App','App.xcodeproj','project.pbxproj'), encoding='utf-8').read()
ids = re.findall(r'PRODUCT_BUNDLE_IDENTIFIER = ([^;]+);', pbx)
check('2 Bundle ID が2つとも jp.soramemo.app', ids == ['jp.soramemo.app', 'jp.soramemo.app'], ids)
check('2 取り消した jp.soramemo.ios が残らない', 'jp.soramemo.ios' not in pbx and 'jp.soramemo.ios' not in json.dumps(cfg))
blocks = re.findall(r'/\* (Debug|Release) \*/ = \{\s*isa = XCBuildConfiguration;(.*?)name = \1;', pbx, re.S)
app_blocks = [(n, b) for n, b in blocks if 'PRODUCT_BUNDLE_IDENTIFIER' in b]
check('3 アプリの設定は Debug と Release の2つ', sorted(n for n, _ in app_blocks) == ['Debug', 'Release'], [n for n, _ in app_blocks])
check('3 チーム ID が2つとも 757VRR7VZP', all('DEVELOPMENT_TEAM = 757VRR7VZP;' in b for _, b in app_blocks) and pbx.count('DEVELOPMENT_TEAM') == 2)
plist = open(os.path.join(APP,'ios','App','App','Info.plist'), encoding='utf-8').read()
check('4 Info.plist は $(PRODUCT_BUNDLE_IDENTIFIER)', re.search(r'<key>CFBundleIdentifier</key>\s*<string>\$\(PRODUCT_BUNDLE_IDENTIFIER\)</string>', plist) is not None)
rd = open(os.path.join(APP,'README.md'), encoding='utf-8').read()
check('5 README に jp.soramemo.app と 757VRR7VZP', 'jp.soramemo.app' in rd and '757VRR7VZP' in rd)
check('5 README に取り消した jp.soramemo.ios が残らない', 'jp.soramemo.ios' not in rd)
check('5 README の Personal Team を選ぶ手順は消えた', 'Personal Team）を選ぶ' not in rd)
print('\n' + ('すべて成功' if not fails else ('NG ' + str(len(fails)) + ' 件')))
sys.exit(1 if fails else 0)
