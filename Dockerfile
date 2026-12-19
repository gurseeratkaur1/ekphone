FROM public.ecr.aws/lambda/python:3.12
COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY integrations/ ${LAMBDA_TASK_ROOT}/
COPY backend/ ${LAMBDA_TASK_ROOT}/backend/
CMD ["backend.api.api"]
