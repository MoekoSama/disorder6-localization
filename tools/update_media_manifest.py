import json
import os
from datetime import datetime

ROOT = r'E:\DISORDER6_合集\00_干净基线\media_export'
MANIFEST_PATH = os.path.join(ROOT, 'media_manifest.json')

def count_files(d, exts=None):
    if not os.path.isdir(d):
        return 0
    n = 0
    for fn in os.listdir(d):
        fp = os.path.join(d, fn)
        if os.path.isfile(fp):
            if exts is None or os.path.splitext(fn)[1].lower() in exts:
                n += 1
    return n

def dir_size(d):
    if not os.path.isdir(d):
        return 0
    total = 0
    for root, _, files in os.walk(d):
        for fn in files:
            total += os.path.getsize(os.path.join(root, fn))
    return total

def load_json(p):
    with open(p, 'r', encoding='utf-8-sig') as f:
        return json.load(f)

existing = load_json(MANIFEST_PATH) if os.path.exists(MANIFEST_PATH) else {}

summary = {
    'updated_at': datetime.now().isoformat(timespec='seconds'),
    'game': 'DISORDER6',
    'platforms': {},
    'previous_summary': existing.get('summary') if isinstance(existing, dict) else None,
}

for plat in ['ps3', 'xbox360']:
    pdir = os.path.join(ROOT, plat)
    img_dir = os.path.join(pdir, 'images')
    vid_dir = os.path.join(pdir, 'videos')

    cr6_man_path = os.path.join(img_dir, 'cr6ti_cr8ct_manifest.json')
    cac7_man_path = os.path.join(img_dir, 'cac7ti_manifest.json')

    cr6_man = load_json(cr6_man_path)
    cac7_man = load_json(cac7_man_path)

    cr6_cnt = sum(1 for x in cr6_man if x['type'] == 'Cr6Ti')
    cr6_fl2 = sum(1 for x in cr6_man if x['type'] == 'Cr6Ti' and (int(x['flags'], 16) & 0xFF) == 2)
    cr6_fl3 = sum(1 for x in cr6_man if x['type'] == 'Cr6Ti' and (int(x['flags'], 16) & 0xFF) == 3)
    cr8_cnt = sum(1 for x in cr6_man if x['type'] == 'Cr8CT')

    cac7_objs = len({x['offset'] for x in cac7_man})
    cac7_frames = len(cac7_man)
    cac7_word16_exact = sum(1 for x in cac7_man if x.get('word16_exact'))
    cac7_rem_dist = {}
    for x in cac7_man:
        k = str(x.get('rem_bytes', 'unknown'))
        cac7_rem_dist[k] = cac7_rem_dist.get(k, 0) + 1

    plat_info = {
        'videos_dir': vid_dir,
        'videos_count': count_files(vid_dir),
        'images': {
            'external_png_count': count_files(os.path.join(img_dir, 'external'), {'.png'}),
            'rio_uncompressed_png_count': count_files(os.path.join(img_dir, 'rio_uncompressed'), {'.png'}),
            'cr6ti': {
                'dir': os.path.join(img_dir, 'cr6ti'),
                'count': cr6_cnt,
                'opaque_fl2': cr6_fl2,
                'transparent_fl3': cr6_fl3,
                'png_files_on_disk': count_files(os.path.join(img_dir, 'cr6ti'), {'.png'}),
                'manifest': cr6_man_path,
            },
            'cr8ct': {
                'dir': os.path.join(img_dir, 'cr8ct'),
                'count': cr8_cnt,
                'png_files_on_disk': count_files(os.path.join(img_dir, 'cr8ct'), {'.png'}),
            },
            'cac7ti': {
                'dir': os.path.join(img_dir, 'cac7ti'),
                'objects': cac7_objs,
                'frames': cac7_frames,
                'word16_exact': cac7_word16_exact,
                'rem_bytes_distribution': cac7_rem_dist,
                'png_files_on_disk': count_files(os.path.join(img_dir, 'cac7ti'), {'.png'}),
                'manifest': cac7_man_path,
            },
        },
        'total_bytes': dir_size(pdir),
    }

    if plat == 'ps3':
        plat_info['images']['trophy_trp_files'] = count_files(os.path.join(img_dir, 'trophy_trp'))
        plat_info['images']['trophy_trp_png_count'] = count_files(os.path.join(img_dir, 'trophy_trp'), {'.png'})
    else:
        xpr_dec = os.path.join(img_dir, 'xpr_decoded')
        plat_info['images']['external_xpr_count'] = count_files(os.path.join(img_dir, 'external_xpr'), {'.xpr'})
        plat_info['images']['xpr_decoded'] = {
            'dir': xpr_dec,
            'resource_xpr_status': 'empty_xpr2_container (num_res=0, data_sz=0)',
            'arial_16_xpr_status': 'decoded_512x84_A4R4G4B4_linear_8in16 + 4 monochrome RGBA channel splits + raw FontData.bin',
            'png_files_on_disk': count_files(xpr_dec, {'.png'}),
            'files': sorted(os.listdir(xpr_dec)) if os.path.isdir(xpr_dec) else [],
        }

    summary['platforms'][plat] = plat_info

with open(MANIFEST_PATH, 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)

# Verify JSON loads cleanly
reloaded = load_json(MANIFEST_PATH)
print('Verified media_manifest.json OK!')
for plat in ['ps3', 'xbox360']:
    im = reloaded['platforms'][plat]['images']
    print(f"[{plat}] Cr6Ti={im['cr6ti']['png_files_on_disk']} (fl2={im['cr6ti']['opaque_fl2']}, fl3={im['cr6ti']['transparent_fl3']}), Cr8CT={im['cr8ct']['png_files_on_disk']}, CAC7Ti={im['cac7ti']['objects']} objs / {im['cac7ti']['png_files_on_disk']} frames (word16_exact={im['cac7ti']['word16_exact']}, rem={im['cac7ti']['rem_bytes_distribution']}), uncomp={im['rio_uncompressed_png_count']}, ext={im['external_png_count']}, total_MB={reloaded['platforms'][plat]['total_bytes']/1048576:.1f}")
