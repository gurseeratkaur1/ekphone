FROM public.ecr.aws/lambda/python:3.12
COPY requirements.txt ${LAMBDA_TASK_ROOT}/
COPY scheduling_engine/requirements.txt ${LAMBDA_TASK_ROOT}/scheduling_engine/requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY scheduling_engine/*.py ${LAMBDA_TASK_ROOT}/scheduling_engine/
COPY backend/*.py ${LAMBDA_TASK_ROOT}/backend/
CMD ["backend.api.api"]
