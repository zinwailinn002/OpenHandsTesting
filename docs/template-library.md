# Template & Style Library

Edit ကို အလွှာ ၃ ခု ခွဲထားလို့ **template ၁၂ ခု × style ၁၄ ခု = ပေါင်းစပ်မှု ၁၆၈ မျိုး** ထုတ်လို့ရတယ်။

| အလွှာ | ဘာလဲ | ဘယ်မှာလဲ | ဘယ်သူ ဆုံးဖြတ်လဲ |
|---|---|---|---|
| **Template** | ဇာတ်ကြောင်း — ဘယ် shot ပြီးရင် ဘယ် shot၊ ဘယ်နှစ် beat | `prototype/library/templates/` | ပုံသေ (research ကနေ) |
| **Style** | ပုံစံ — tempo၊ speed၊ အရောင်၊ transition၊ music၊ စာလုံးပုံစံ | `prototype/library/styles/` | ပုံသေ preset |
| **Project** | Footage — clip တစ်ခုချင်းမှာ ဘာ shot ပါလဲ၊ ဘယ်အချိန်၊ subject ဘယ်နေရာ + စာသား | `prototype/projects/` | **AI** (clip တွေကို ကြည့်ပြီး) |

Template တွေကို **beat** နဲ့ တိုင်းထားလို့ style ပြောင်းရင် အရှည်လည်း အလိုအလျောက် ပြောင်းတယ် —
Dark (140 BPM) မှာ တိုပြီး မြန်၊ Cinematic (80 BPM) မှာ ရှည်ပြီး အေးဆေး။ Cut တိုင်း beat ပေါ် ကျတယ်။

## Templates

| ID | အမည် | လိုတဲ့ shot | ဘာအတွက် |
|---|---|---|---|
| `process_reveal` | Stencil ကနေ အပြီးထိ | process, reveal (+stencil) | tattoo တိုင်းနီးပါး |
| `satisfying_timelapse` | အမြန် Timelapse | process, reveal | နေ့စဉ် post၊ အလုပ်များတဲ့နေ့ |
| `coverup_before_after` | Cover-up အဟောင်း → အသစ် | before, process, reveal (+stencil) | cover-up / rework — အပေါ်/အောက် ယှဉ်ပြ |
| `fresh_vs_healed` | Fresh vs Healed | reveal, healed | ယုံကြည်မှု — ကျက်ပြီး လက်ရာ |
| `design_to_skin` | ပုံကြမ်း → အရေပြား | design, process, reveal (+stencil) | custom design |
| `flash_drop` | Flash sheet ကြေညာ | flash_sheet, flash_detail | booking ရဖို့ (ထိုးနေတဲ့ clip မလို) |
| `reaction_reveal` | Client Reaction | process, reaction, reveal | ခံစားချက် အပြည့်ဆုံး (ခွင့်ပြုချက် လို) |
| `ink_reveal` | မင်ရည်ကနေ Reveal | process, reveal (+stencil) | ရေထဲက မင်ရည် intro + beat တိုင်း စာလုံး → မင်ရည်ပြန့် transition → speed-ramp montage → reveal → BOOK NOW card။ `ink_drop` နဲ့ အကောင်းဆုံး |
| `healed_lookbook` | ထိုးပြီးသား Lookbook | hero, hero_end, detail, reveal | ထိုးနေတဲ့ clip မလို။ hero ပေါ်မှာ hook စာလုံး → healed detail montage (၁ cut / 2 beat) → drop မှာ reveal slow-mo → hero + BOOK NOW။ `neon_night` နဲ့ အကောင်းဆုံး |
| `studio_day` | Studio ရဲ့ တစ်နေ့တာ | establish, process, piece (၄ ခု), artist | တံခါးကြားက intro + hook စာလုံး → ဆရာ/client အမျိုးမျိုး ထိုးနေတဲ့ montage → drop မှာ ပြီးသွားတဲ့ tattoo ၄ ခု screen ၄ ကွက် (beat တိုင်း တစ်ကွက်) → ပြုံးနေတဲ့ ဆရာ + BOOK NOW။ Tattoo မတူတဲ့ clip အများကြီး (တစ်ပတ်စာ recap) အတွက် |
| `ritual_reveal` | ထိုးမယ့် အကြို ရိုးရာ → Reveal | tease, prep, process, wipe, reveal | စက္ကန့်ဝက် tease → လက်အိတ်ဝတ်/မင်ပြင် cinematic shot ပေါ် hook စာလုံး → မင်ရည်ပြန့်ပြီး ထိုးနေတာ (speed ramp) → ဝါဂွမ်းသုတ် slow-mo → drop မှာ tattoo အပြည့် → BOOK NOW။ `ink_drop` နဲ့ အကောင်းဆုံး |
| `hours_in_seconds` | နာရီများစွာကို စက္ကန့်ပိုင်းနဲ့ (fake time-lapse) | reveal (လက်မပါတဲ့ frame ၁ ခု) | ပြီးသွားတဲ့ tattoo frame တစ်ခုကနေ အရေပြားအလွတ် → stencil → မျဉ်း → အရိပ် ပြန်ဖန်တီးပြီး 'ကြီးထွားလာ' အောင်ပြ + နာရီ counter (`growth.py`)။ Project မှာ `"growth": {"hours": 4}` ထည့်ရင် counter ပြောင်းတယ်။ နောက်ခံ ရှုပ်ရင် (လက်ကောက်၊ အဝတ်) `"box": [x0,y0,x1,y1]` (0–1) နဲ့ tattoo နေရာကို editor က ဘောင်ခတ်ပေးရတယ် — box ထဲမှာ အရောင်စုံ မင်ကိုပါ သိတယ်။ Blackwork / linework နဲ့ အကောင်းဆုံး၊ အရောင်စုံလည်း ရတယ် |

## Styles

| ID | အမည် | Music | ပုံစံ | ကိုက်တာ |
|---|---|---|---|---|
| `energetic` | မြန်ပြီး Energy ပြည့် | Beat 120 BPM | 4× မြန်၊ beat ပေါ်ဖြတ်၊ reveal မှာ flash | TikTok reach |
| `cinematic` | ရုပ်ရှင်ဆန် | Ambient 80 BPM | အဖြူအမည်း → reveal မှ အရောင်၊ crossfade၊ grain | Fine line၊ realism |
| `dark_edgy` | မှောင်ပြီး ကြမ်း | Trap 140 BPM | Contrast ပြင်း၊ glitch၊ 6× montage၊ drop မတိုင်ခင် တိတ် | Blackwork၊ tribal၊ dark art |
| `vintage` | Film ဟောင်းဆန် | Lo-fi 84 BPM + vinyl | အရောင်မှိန်၊ နွေး၊ grain ထူ | Traditional၊ old school |
| `soft_bright` | နူးညံ့ပြီး လင်း | Piano ambient 92 BPM | လင်း၊ အရောင်ပါး၊ ဖြည်းဖြည်း crossfade | Fine line၊ minimal၊ ပန်းပွင့် |
| `ink_drop` | မင်ရည်ကျ | Trap 140 BPM | မင်ရည်ပုံ transition (ink matte)၊ speed ramp (3× → 0.55×)၊ montage က အရောင်ပါး၊ reveal မှ အရောင်အပြည့်၊ Anton စာလုံးကြီး beat နဲ့ ခုန်ပေါ် | Blackwork၊ bold color၊ အင်္ဂလိပ် caption |
| `neon_night` | နီယွန် ညအလင်း | Beat 124 BPM | Teal အရိပ် + နွေးတဲ့ အသား၊ slide/white-flash transition၊ RGB glitch နည်းနည်း၊ Anton စာလုံး beat နဲ့ | Healed tattoo၊ portfolio၊ အင်္ဂလိပ် caption |
| `noir` | Noir (အဖြူအမည်း ရုပ်ရှင်) | Ambient 72 BPM | contrast ပြင်း အဖြူအမည်း၊ ရုပ်ရှင် letterbox ဘား၊ dissolve | Blackwork၊ realism |
| `vhs` | VHS ကက်ဆက်ခွေ | Lo-fi 86 BPM | အရောင်ပြင်း၊ RGB ကွဲ၊ scanline၊ `PLAY >` + အချိန်ပြေး | Traditional၊ old school၊ ပျော်စရာ |
| `luxury_gold` | ရွှေရောင် ဇိမ်ခံ | Ambient 84 BPM | ရွှေရောင် grade + စာလုံး + ဘောင်ပါး၊ circle-open transition | Fine line၊ ornamental၊ premium |
| `minimal_white` | အဖြူ ရိုးရိုးလေး | Lo-fi 90 BPM | လင်း၊ အရောင်လျှော့၊ အဖြူ fade၊ အမည်း CTA | Fine line၊ minimalist |
| `horror_red` | ကြောက်စရာ အနီ | Trap 150 BPM | မှောင်တဲ့ အနီ grade၊ glitch ပြင်း၊ အနီ flash၊ အမည်း dip | Dark art၊ horror၊ skull |
| `synthwave` | ၈၀ ခုနှစ် ပန်းရောင်/ပြာ | Synth 118 BPM | ပန်းရောင်-ပြာ grade၊ ပန်းရောင် စာလုံး၊ glitch နည်းနည်း | Neo-traditional၊ colour |
| `polaroid` | Polaroid ဓာတ်ပုံ | Lo-fi 80 BPM | Polaroid ဘောင်၊ နာမည်က ဘောင်အောက်ခြေမှာ၊ slide-up | Lookbook၊ small pieces |

## ခလုတ်တစ်ချက်: `make.py` (ဆရာ သုံးဖို့)

```bash
python3 make.py projects/<project>.json            # video ၁ ပုဒ်
python3 make.py projects/<project>.json --count 3  # မတူတဲ့ video ၃ ပုဒ်
```

Template / style ကို ရွေးစရာ မလိုဘူး။ နောက်ကွယ်မှာ:
- **Template:** footage နဲ့ ထုတ်လို့ရတာတွေထဲက ရွေးတယ်။ footage ပိုသုံးနိုင်တဲ့ template ကို ပိုရွေးတတ်ပြီး ဒီ project အတွက် အရင်တစ်ခါ သုံးခဲ့တာကို ကျော်တယ်
- **Style:** ပြီးသွားတဲ့ tattoo frame ကို ကြည့်ပြီး (AI model မသုံး၊ အခမဲ့) **အရောင်စုံလား / အမည်းလား** ခွဲတယ်။ အဲဒါနဲ့ ကိုက်တဲ့ style ကို ပိုရွေးတယ်။ နောက်ဆုံး video ၄ ပုဒ်မှာ သုံးခဲ့တဲ့ style ကို ရှောင်တယ်။ Project မှာ `"vibe": ["dark", "fine_line"]` ထည့်ပြီး ညွှန်လို့လည်း ရတယ်
- ရွေးခဲ့တာတွေကို `out/history.json` မှာ မှတ်ထားလို့ video တွေ တစ်ပုဒ်နဲ့ တစ်ပုဒ် မတူတော့ဘူး
- Template တိုင်း style တိုင်းနဲ့ တွဲလို့ရတယ်: style မှာ မရှိတဲ့ transition / look / asset တွေကို အနီးစပ်ဆုံးနဲ့ အစားထိုးတယ် (ပေါင်းစပ်မှု ၆၈၆ ခု စစ်ပြီး)

## Music

- **ပုံမှန် (`--music auto`)**: style နဲ့ ကိုက်တဲ့ **သီချင်းအစစ်** (Mixkit royalty-free, mood ၁၀ မျိုး × ၃ ပုဒ်) ကို ရွေးတယ်။ `analyze_music.py` က သီချင်းတိုင်းရဲ့ BPM / beat / drop ကို တွက်ထားတယ် → video ရဲ့ cut တွေ သီချင်း beat နဲ့ညီ၊ **reveal က သီချင်းရဲ့ drop ပေါ်ကျ**၊ အသံ -14 LUFS (Reels/TikTok အဆင့်)
- Style → mood: ink_drop/dark_edgy → trap, dark · horror_red → dark, trap · neon_night → house, synthwave · synthwave → synthwave · vhs → hiphop, lofi · luxury_gold → rnb, chill · minimal_white/polaroid/soft_bright → lofi, chill · vintage → lofi, jazz · noir → jazz, cinematic, dark · cinematic → cinematic · energetic → house, hiphop (style JSON ထဲ `music.moods` မှာ ပြင်လို့ရ)
- `--music code` = code နဲ့ ဖန်တီးတဲ့ beat (internet မလိုတဲ့ အရန်)
- `make.py` က video တိုင်းအတွက် **`__nomusic.mp4`** (အသံမပါ) ပါ ထုတ်ပေးတယ် → Instagram/TikTok ထဲမှာ trending sound ထည့်ချင်ရင် အဲ့ဒါကို တင်
- သီချင်းအသစ်: `assets/music/<mood>/` ထဲ mp3 ထည့် → `python3 analyze_music.py`

## အသုံးပြုပုံ

```bash
cd prototype
python3 compose.py --list                                     # template/style အားလုံး
python3 compose.py --project projects/demo_session.json --check   # ဒီ footage နဲ့ ဘာတွေ လုပ်လို့ရလဲ၊ ဘာ shot လိုသေးလဲ
python3 compose.py --project projects/demo_session.json -t process_reveal -s vintage \
    --render out/process_reveal__vintage.mp4
```

`--check` က ဘာ shot လိုသေးလဲ မြန်မာလို ပြောပြတယ် — artist အတွက် **ရိုက်ရမယ့် shot list** အဖြစ် သုံးလို့ရတယ်:

```
  MISSING  fresh_vs_healed: healed = အနာကျက်ပြီး ပုံ/clip (သဘာဝအလင်း၊ ထောင့်တူ)
  OK       process_reveal
```

## Template / Style အသစ် ထပ်ထည့်နည်း
JSON ဖိုင် တစ်ခု ထပ်ထည့်ရုံပဲ — code ပြင်စရာ မလို (grade/music အမျိုးအစား အသစ် မဟုတ်ရင်)။
- Template slot: `role`, `shot`, `beats`, `speed` (real/slow/slowmo/fast/fastest), `zoom` (none/push/pull/punch/tight),
  `montage`, `freeze`, `split` + `split_text`, `look` (default/accent/…), `drop`, `text`, `optional`,
  `pool` (montage မှာ role အများ သုံး), `ramp` (style ရဲ့ speed ramp သုံး), `words` (စာသားကြောင်းတွေကို beat အလိုက် တစ်ကြောင်းချင်း),
  `asset` (style ရဲ့ stock clip, ဥပမာ ရေထဲက မင်ရည်), `card` (အရောင် card, ဥပမာ `"#000000"`), `transition_in` (style ရဲ့ transition နာမည်)
- Style: `music` (style/bpm), `speeds`, `cut_beats`, `transition`, `grades`, `grain`, `glitch`, `flash_on_drop`,
  `uppercase`, `fade_out`, `text` (hook/label/cta/tag), `ramp` ([မြန်, နှေး, အချိုး]), `assets`, `transitions`
  (`{"type": "ink", "matte": …}` သို့ FFmpeg xfade နာမည် တစ်ခုခု)
- Text style `kinetic`: Anton စာလုံး၊ `size`/`sizes`၊ `fade` (0 = beat ပေါ် ဖြတ်)၊ `pop` (ခုန်ဝင်လာတဲ့ အရှိန်)

Caption ဘာသာ: AI (`brain.py`, `restyle.py`) က default **အင်္ဂလိပ်** လို ရေးတယ်။ မြန်မာလို လိုချင်ရင် `--lang my`။


- `grid` slot (template): `{"grid": "piece", "stagger_beats": 1}` — role တစ်ခုရဲ့ shot ၄ ခုကို 2×2 (ကွက်တစ်ခုစီ 540×960, 9:16) ခွဲပြ၊ ကွက် k က `k × stagger_beats` beat ကျမှ အဖြူ flash နဲ့ ပေါ်တယ်။

> Style တစ်ခုမှာ template လိုတဲ့ transition မရှိရင် (ဥပမာ neon_night မှာ `ink_burst` မရှိ) အနီးစပ်ဆုံး transition (zoom → whip → dip) ကို အလိုအလျောက် သုံးတယ်။ ဒါကြောင့် template တိုင်း style တိုင်းနဲ့ တွဲလို့ရတယ်။
