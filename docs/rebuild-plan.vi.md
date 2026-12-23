# Kế hoạch rebuild

[English](rebuild-plan.md) · **Tiếng Việt**

## Hiện trạng trước khi sửa

Thư mục làm việc `pixel-character-draft` là **thư mục rỗng**: không có file nào và chưa phải git repo. Repo đích trên GitHub, `pixel-character-craft`, cũng trống. Không có gì để giữ, refactor hay di chuyển, nên đây là bản dựng mới. Cột "cũ" trong bảng mapping vì thế là repo tham khảo.

## Nguyên tắc

1. **Một nguồn duy nhất.** Mỗi con số chỉ nằm ở một file JSON trong `assets/`. Test so tài liệu với dữ liệu.
2. **Một bộ skill cho hai agent.** Cùng một thư mục `skills/pixel-character-sprites/`, không có bản riêng cho từng agent. Khác biệt duy nhất là `agents/openai.yaml`, file mà Claude Code bỏ qua.
3. **`SKILL.md` mỏng.** Script quyết định bước tiếp theo qua lệnh `next`; agent chỉ đọc reference khi cần.
4. **Không phụ thuộc nhà cung cấp ảnh.** Skill tạo prompt và card. Ảnh đến từ công cụ của agent hoặc từ người dùng.
5. **Thà báo lỗi còn hơn trả ảnh hỏng.** Extractor và QC đọc lưới từ file đi kèm card, nên không thể lệch kích thước với card.

## Cấu trúc

```text
pixel-character-craft/
├── README.md                     bản tiếng Việt: README.vi.md
├── LICENSE
├── docs/                         REA và kế hoạch này; bản tiếng Việt: *.vi.md
├── scripts/install.sh            cài, cập nhật, gỡ cho hai agent
├── skills/pixel-character-sprites/
│   ├── SKILL.md                  điểm vào chung
│   ├── agents/openai.yaml        tên hiển thị trong Codex
│   ├── assets/                   size, pose, loài, prompt, style mẫu
│   ├── references/               đọc khi cần
│   └── scripts/
│       ├── pixelchar.py          lệnh duy nhất agent gọi
│       └── pxc/                  rig, card, extract, QC, xuất sheet
└── tests/                        test và dry-run với image model giả lập
```

Tên `pixel-character-sprites` mô tả đúng việc skill làm, vì Codex bản mới mặc định chỉ cho model thấy tên skill.

## Mapping

| `nb3-pixel-character-craft` | Repo này |
|---|---|
| `SKILL.md` (192 dòng) | `SKILL.md` ngắn, cộng lệnh `next` |
| `references/prompt-templates.md` | `assets/prompts/*.txt` và `references/troubleshooting.md` |
| `references/engine-import-guide.md` | `references/engines.md`, cộng file xuất Godot và Aseprite JSON |
| `tools/build_mannequin_library.py`, `build_side2_mannequins.py` | `pxc/raster.py`, `pxc/human.py`, `assets/profiles.json`, `assets/poses.json` |
| `tools/build_quad_mannequins.py` | `pxc/quadruped.py`, `assets/species.json` |
| `tools/extract_nb3_strip.py` (4 đường xử lý) | `pxc/extract.py` (1 đường) |
| `tools/stabilize_strip.py` | `pxc/qc.py`; bỏ phần dịch khung |
| `tools/assemble_sheet.py` | `pxc/sheet.py`, `pxc/job.py` |
| `mannequins/` (6,8 MB) | `pxc/cards.py` sinh card khi cần |
| `mannequins/actions/` | Vẽ lại thành dữ liệu pose trong `poses.json` |
| `starters/` | 8 style trong `assets/starters/`, lấy từ `samples/` |
| `samples/`, `viewer/` | Bỏ; thay bằng ảnh và GIF trong `preview/` của mỗi job |
| `studio_64` | `studio_80`: cùng người mẫu, ô rộng hơn để đủ chỗ cho tóc |
| Không có | combat, turnaround, installer, test |

## Các bước

- [x] Đọc và đo repo gốc, tra chuẩn skill của hai agent
- [x] Viết lại rig dạng dữ liệu, đối chiếu từng frame với bản gốc
- [x] Card kèm file mô tả lưới, extractor, QC, xuất sheet
- [x] Luồng job: `setup`, `next`, `approve`, `redo`, `build`
- [x] `SKILL.md`, references, installer, README
- [x] Lint, test, ba dry-run
- [x] Review chéo bằng nhiều agent, sửa các lỗi được xác nhận
- [ ] Vẽ thử với image model thật, rồi chỉnh ngưỡng QC

## Chưa kiểm chứng

- `[UNVERIFIED]` Model thật bám pose card tốt đến đâu, nhất là các pose combat mới.
- `[UNVERIFIED]` Ngưỡng QC. Chúng được chỉnh trên ảnh giả lập; chỉ phần đọc lưới đã thử với 4 ảnh có sẵn của repo gốc.
- `[UNVERIFIED]` Skill hiện và chạy trong Claude Code và Codex. Máy này không có CLI của hai agent trên PATH; cấu trúc dựa trên tài liệu chính thức.
- `[UNVERIFIED]` Import vào Godot, Phaser, Unity. File được sinh theo tài liệu định dạng.
