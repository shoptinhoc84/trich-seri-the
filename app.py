import re
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import pytesseract
import streamlit as st
from PIL import Image, ImageOps

st.set_page_config(page_title="Trích xuất thẻ RFID", page_icon="🎫", layout="wide")
st.title("🎫 TRÍCH XUẤT SERIAL NUMBER – RFID")
st.caption("Tách từng thẻ trong ảnh → đọc Serial ở cạnh dưới → tạo CSV 3 cột để import.")

with st.sidebar:
    st.header("Thiết lập")
    stt_start = st.number_input("STT bắt đầu", min_value=1, value=1, step=1)
    stt_end = st.number_input("STT kết thúc", min_value=1, value=90, step=1)
    prefix = st.text_input("Tiền tố mã thẻ", value="HV")
    code_start = st.number_input("Số mã thẻ bắt đầu", min_value=0, value=3000, step=1)
    st.divider()
    remove_first = st.number_input("Số ký tự đầu cần bỏ", min_value=0, max_value=9, value=3)
    serial_length = st.number_input("Độ dài Serial gốc", min_value=1, max_value=20, value=10)
    st.caption("Ví dụ: 0005304198 → bỏ 3 số đầu → 5304198")

def find_card_boxes(rgb):
    """Tìm các thẻ nền sáng trên nền xanh bằng contour."""
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    # Ngưỡng sáng để tách mặt thẻ khỏi nền xanh.
    mask = cv2.threshold(gray, 145, 255, cv2.THRESH_BINARY)[1]
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    boxes = []
    min_area = h * w * 0.012
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        area = bw * bh
        ratio = bw / max(bh, 1)
        if area >= min_area and 1.15 <= ratio <= 2.5 and bw > w * 0.18:
            # Nới nhẹ khung để không cắt mất dòng serial sát mép thẻ.
            pad = max(3, int(min(bw, bh) * 0.012))
            x1, y1 = max(0, x-pad), max(0, y-pad)
            x2, y2 = min(w, x+bw+pad), min(h, y+bh+pad)
            boxes.append((x1, y1, x2, y2))

    # Loại khung lồng/trùng nhau, giữ khung thẻ lớn nhất.
    boxes.sort(key=lambda b: (b[1], b[0], -((b[2]-b[0])*(b[3]-b[1]))))
    filtered = []
    for box in boxes:
        x1, y1, x2, y2 = box
        duplicate = False
        for q in filtered:
            ix1, iy1 = max(x1, q[0]), max(y1, q[1])
            ix2, iy2 = min(x2, q[2]), min(y2, q[3])
            inter = max(0, ix2-ix1) * max(0, iy2-iy1)
            area = (x2-x1)*(y2-y1)
            if inter / max(area, 1) > 0.65:
                duplicate = True
                break
        if not duplicate:
            filtered.append(box)

    # Sắp xếp theo hàng: gom các thẻ có tâm Y gần nhau.
    filtered.sort(key=lambda b: ((b[1]+b[3])//2, b[0]))
    rows = []
    for b in filtered:
        cy = (b[1]+b[3]) / 2
        placed = False
        for row in rows:
            row_cy = np.mean([(z[1]+z[3])/2 for z in row])
            if abs(cy-row_cy) < (b[3]-b[1]) * 0.45:
                row.append(b)
                placed = True
                break
        if not placed:
            rows.append([b])
    ordered = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda b: b[0]))
    return ordered

def ocr_serial_from_card(card_rgb):
    """OCR chỉ vùng chân thẻ; lấy chuỗi số đầu tiên đủ độ dài."""
    h, w = card_rgb.shape[:2]
    # Serial nằm sát cạnh dưới; loại phần tên viết tay ở phía trên.
    y1 = int(h * 0.72)
    roi = card_rgb[y1:h, int(w*0.20):int(w*0.98)]
    gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
    gray = cv2.resize(gray, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    gray = cv2.bilateralFilter(gray, 7, 45, 45)

    variants = [
        cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
        cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                              cv2.THRESH_BINARY, 31, 11),
    ]
    for img in variants:
        for psm in (7, 6, 11):
            txt = pytesseract.image_to_string(
                img,
                config=f"--oem 3 --psm {psm} -c tessedit_char_whitelist=0123456789"
            )
            groups = re.findall(r"\d+", txt)
            for g in groups:
                if len(g) == int(serial_length):
                    return g
            # OCR đôi khi tách dãy thành nhiều nhóm do khoảng cách ký tự.
            joined = "".join(groups)
            match = re.search(rf"\d{{{int(serial_length)}}}", joined)
            if match:
                return match.group(0)
    return ""

def process_image(pil_image, filename):
    pil_image = ImageOps.exif_transpose(pil_image).convert("RGB")
    rgb = np.array(pil_image)
    boxes = find_card_boxes(rgb)
    results = []
    if not boxes:
        return [{
            "Ảnh nguồn": filename, "Thẻ": 1, "Serial gốc": "",
            "Serial Number": "", "Trạng thái": "Không tìm thấy khung thẻ"
        }]
    for idx, (x1, y1, x2, y2) in enumerate(boxes, 1):
        card = rgb[y1:y2, x1:x2]
        raw = ocr_serial_from_card(card)
        result = raw[int(remove_first):] if len(raw) > int(remove_first) else ""
        results.append({
            "Ảnh nguồn": filename, "Thẻ": idx, "Serial gốc": raw,
            "Serial Number": result,
            "Trạng thái": "OK" if result else "Không đọc được – nhập tay"
        })
    return results

if stt_end < stt_start:
    st.error("STT kết thúc phải lớn hơn hoặc bằng STT bắt đầu.")
    st.stop()

capacity = int(stt_end - stt_start + 1)
st.info(f"STT {stt_start}–{stt_end} · {capacity} thẻ · Mã thẻ {prefix}{int(code_start)} trở đi")

uploads = st.file_uploader(
    "Tải một hoặc nhiều ảnh chụp thẻ",
    type=["jpg", "jpeg", "png", "webp", "bmp"],
    accept_multiple_files=True
)

if "rfid_rows" not in st.session_state:
    st.session_state.rfid_rows = []

if uploads and st.button("🔎 Tách thẻ và nhận diện Serial", type="primary", use_container_width=True):
    all_rows = []
    progress = st.progress(0)
    for i, file in enumerate(uploads):
        try:
            all_rows.extend(process_image(Image.open(file), file.name))
        except Exception as exc:
            all_rows.append({
                "Ảnh nguồn": file.name, "Thẻ": 1, "Serial gốc": "",
                "Serial Number": "", "Trạng thái": f"Lỗi xử lý: {exc}"
            })
        progress.progress((i+1)/len(uploads))
    st.session_state.rfid_rows = all_rows

if st.session_state.rfid_rows:
    st.subheader("1. Kiểm tra kết quả OCR")
    edited = st.data_editor(
        pd.DataFrame(st.session_state.rfid_rows),
        use_container_width=True,
        hide_index=True,
        num_rows="dynamic",
        column_config={
            "Ảnh nguồn": st.column_config.TextColumn(disabled=True),
            "Thẻ": st.column_config.NumberColumn(disabled=True),
            "Serial gốc": st.column_config.TextColumn(),
            "Serial Number": st.column_config.TextColumn(help="Đã bỏ số ký tự đầu; có thể sửa trực tiếp."),
            "Trạng thái": st.column_config.TextColumn(disabled=True),
        },
        key="rfid_editor"
    )

    st.subheader("2. CSV import – đúng 3 cột")
    values = edited["Serial Number"].fillna("").astype(str).str.strip().tolist()
    values = [v for v in values if v]
    if len(values) > capacity:
        st.warning(f"Nhận diện được {len(values)} số, vượt quá {capacity} STT. Chỉ xuất {capacity} dòng đầu.")
        values = values[:capacity]

    output = pd.DataFrame([
        {
            "STT": int(stt_start) + i,
            "Serial Number": str(serial),
            "Mã thẻ": f"{prefix}{int(code_start)+i}"
        }
        for i, serial in enumerate(values)
    ], columns=["STT", "Serial Number", "Mã thẻ"])

    st.dataframe(output, use_container_width=True, hide_index=True)
    if len(values) < capacity:
        st.warning(f"Còn thiếu {capacity-len(values)} Serial. Hãy sửa/thêm dòng ở bảng OCR trước khi tải.")

    csv_bytes = output.to_csv(
        index=False, header=False, encoding="utf-8-sig", lineterminator="\n"
    ).encode("utf-8-sig")
    st.download_button(
        "⬇️ Tải CSV import RFID",
        data=csv_bytes,
        file_name="rfidcard_import.csv",
        mime="text/csv",
        type="primary",
        use_container_width=True
    )
    if st.button("Xóa kết quả để xử lý ảnh khác"):
        st.session_state.rfid_rows = []
        st.rerun()
    st.caption("CSV không có dòng tiêu đề, gồm đúng 3 cột: STT, Serial Number, Mã thẻ.")
else:
    st.markdown("""
    **Cách sử dụng**
    1. Chọn STT bắt đầu/kết thúc.
    2. Nhập tiền tố mã thẻ (HV) và số bắt đầu (3000).
    3. Tải ảnh lên rồi bấm **Tách thẻ và nhận diện Serial**.
    4. Kiểm tra/sửa các dòng OCR không đọc được.
    5. Tải CSV để import.
    """)
    st.warning("Bản này OCR từng thẻ riêng, tập trung vào vùng Serial phía dưới thẻ. Luôn kiểm tra số trước khi import.")
