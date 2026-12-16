# 인스타 성과 대시보드

인스타그램 게시물·계정 성과를 Google Sheets에서 읽어 보여 주는 Streamlit 대시보드입니다.
시트 연결 정보가 없으면 지어낸 예시 데이터로 뜹니다. 연결하면 구글로 로그인한 허용된 계정만 볼 수 있습니다.

```bash
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py --server.address localhost
```

- Python 3.14
- 이 레포의 파일은 다른 레포에서 자동으로 복사됩니다. 여기서 직접 고친 내용은 다음 반영 때 사라집니다.
- 키·시트 ID·실제 데이터는 이 레포에 두지 않습니다.
