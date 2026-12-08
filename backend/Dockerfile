FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
# task-b1：冻态写口两档包必须随镜像接到冻态写路径
COPY write_hold_buffer ./write_hold_buffer
COPY write_reject_gate ./write_reject_gate
EXPOSE 14300
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "14300"]
