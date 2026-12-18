# RFID Card OCR – Streamlit

## Deploy lên Streamlit Community Cloud
1. Giải nén ZIP này.
2. Đưa `app.py`, `requirements.txt`, `packages.txt` lên một GitHub repository.
3. Vào Streamlit Community Cloud, chọn repository và file `app.py` để deploy.

## Chạy trên máy tính
Cài Python 3.10+, cài Tesseract OCR (Windows cần cài riêng và thêm vào PATH), sau đó:

```bash
pip install -r requirements.txt
streamlit run app.py
```

Ứng dụng mặc định nhận diện Serial gốc 10 chữ số và bỏ 3 ký tự đầu. Có thể thay đổi trong sidebar. CSV import được xuất không có tiêu đề, đúng 3 cột: STT, Serial Number, Mã thẻ. Luôn kiểm tra OCR trước khi import.
