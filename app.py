import re
import cv2
import numpy as np
import pandas as pd
import pytesseract
import streamlit as st
from PIL import Image, ImageOps

st.set_page_config(page_title='Trích xuất thẻ RFID', page_icon='🎫', layout='wide')
st.title('🎫 TRÍCH XUẤT SERIAL NUMBER – RFID')
st.caption('Tải ảnh thẻ lên → nhận diện Serial → tạo mã thẻ → xuất CSV import.')

with st.sidebar:
    st.header('Thiết lập')
    stt_start = st.number_input('STT bắt đầu', min_value=1, value=1, step=1)
    stt_end = st.number_input('STT kết thúc', min_value=1, value=90, step=1)
    prefix = st.text_input('Tiền tố mã thẻ', value='HV')
    code_start = st.number_input('Số mã thẻ bắt đầu', min_value=0, value=3000, step=1)
    st.divider()
    remove_first = st.number_input('Số ký tự đầu cần bỏ', min_value=0, max_value=9, value=3)
    expected_digits = st.number_input('Độ dài Serial gốc (0 = tự nhận)', min_value=0, max_value=20, value=10)


def read_serials(pil):
    im = ImageOps.exif_transpose(pil).convert('RGB')
    arr = np.array(im)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.bilateralFilter(gray, 9, 75, 75)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    raw = pytesseract.image_to_string(bw, config='--oem 3 --psm 11 -c tessedit_char_whitelist=0123456789')
    chunks = re.findall(r'(?<!\d)\d(?:[\s-]*\d){6,15}(?!\d)', raw)
    found = []
    for chunk in chunks:
        digits = re.sub(r'\D', '', chunk)
        if expected_digits and len(digits) != expected_digits:
            continue
        if len(digits) > remove_first and digits not in found:
            found.append(digits)
    return found

if stt_end < stt_start:
    st.error('STT kết thúc phải lớn hơn hoặc bằng STT bắt đầu.')
    st.stop()
count = int(stt_end - stt_start + 1)
st.info(f'Khoảng STT: {stt_start}–{stt_end} · {count} dòng · Mã thẻ bắt đầu: {prefix}{int(code_start)}')
files = st.file_uploader('Chọn một hoặc nhiều ảnh thẻ', type=['png','jpg','jpeg','webp','bmp'], accept_multiple_files=True)
if 'recognized' not in st.session_state:
    st.session_state.recognized = []
if files and st.button('🔎 Nhận diện Serial từ ảnh', type='primary', use_container_width=True):
    rows = []
    bar = st.progress(0)
    for idx, f in enumerate(files):
        try:
            nums = read_serials(Image.open(f))
            if nums:
                for n in nums:
                    rows.append({'Ảnh nguồn': f.name, 'Serial gốc': n, 'Serial Number': n[remove_first:]})
            else:
                rows.append({'Ảnh nguồn': f.name, 'Serial gốc': '', 'Serial Number': ''})
        except Exception:
            rows.append({'Ảnh nguồn': f.name, 'Serial gốc': '', 'Serial Number': ''})
        bar.progress((idx + 1) / len(files))
    st.session_state.recognized = rows

if st.session_state.recognized:
    st.subheader('1. Kiểm tra và sửa Serial Number')
    edited = st.data_editor(pd.DataFrame(st.session_state.recognized), use_container_width=True, num_rows='dynamic',
        column_config={'Ảnh nguồn': st.column_config.TextColumn(disabled=True),
                       'Serial gốc': st.column_config.TextColumn(),
                       'Serial Number': st.column_config.TextColumn(help='Đã bỏ số ký tự đầu theo thiết lập; có thể sửa trực tiếp.')})
    vals = edited['Serial Number'].fillna('').astype(str).str.strip().tolist()
    vals = [v for v in vals if v]
    if len(vals) > count:
        st.warning(f'Có {len(vals)} Serial, vượt quá {count} STT. Chỉ lấy {count} dòng đầu.')
        vals = vals[:count]
    out = pd.DataFrame([{'STT': int(stt_start)+i, 'Serial Number': str(s), 'Mã thẻ': f'{prefix}{int(code_start)+i}'} for i,s in enumerate(vals)],
                        columns=['STT','Serial Number','Mã thẻ'])
    st.subheader('2. Bảng kết quả – đúng 3 cột')
    st.dataframe(out, use_container_width=True, hide_index=True)
    if len(vals) < count:
        st.caption(f'Còn thiếu {count-len(vals)} Serial để đủ khoảng STT đã chọn.')
    # Mẫu import: không có header, ba trường trên mỗi dòng.
    csv_data = out.to_csv(index=False, header=False, encoding='utf-8-sig', lineterminator='\n').encode('utf-8-sig')
    st.download_button('⬇️ Tải CSV để import RFID', csv_data, 'rfidcard_import.csv', 'text/csv', type='primary', use_container_width=True)
    st.warning('OCR có thể đọc nhầm số. Hãy kiểm tra/sửa bảng trước khi import.')
else:
    st.markdown('''**Cách dùng**\n1. Chọn STT bắt đầu/kết thúc.\n2. Nhập tiền tố mã thẻ (HV) và số bắt đầu (3000).\n3. Tải ảnh và bấm Nhận diện.\n4. Kiểm tra, sửa số nếu OCR sai.\n5. Tải CSV để import.\n\nCSV xuất ra không có tiêu đề, gồm đúng 3 cột: STT, Serial Number, Mã thẻ.''')
