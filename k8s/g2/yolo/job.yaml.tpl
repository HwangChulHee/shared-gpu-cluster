apiVersion: batch/v1
kind: Job
metadata:
  name: ${RUN_ID}
  namespace: gpu-training
spec:
  completions: 1
  parallelism: 1
  backoffLimit: 2
  activeDeadlineSeconds: 3600
  template:
    spec:
      serviceAccountName: yolo
      restartPolicy: Never
      nodeSelector:
        workload: gpu
      tolerations:
        - key: nvidia.com/gpu
          operator: Equal
          value: "true"
          effect: NoSchedule
      containers:
        - name: yolo
          image: "${IMAGE_URI}"
          env:
            - name: RUN_ID
              value: "${RUN_ID}"
            - name: DATA_BUCKET
              value: "${DATA_BUCKET}"
            - name: BATCH_SIZE
              value: "${BATCH_SIZE}"
            - name: EPOCHS
              value: "${EPOCHS}"
          resources:
            requests:
              cpu: "2"
              memory: 6Gi
            limits:
              cpu: "3"
              memory: 10Gi
              nvidia.com/gpu: 1
          volumeMounts:
            - name: workspace
              mountPath: /workspace
            - name: shm
              mountPath: /dev/shm
      volumes:
        - name: workspace
          emptyDir:
            sizeLimit: 30Gi
        - name: shm
          emptyDir:
            medium: Memory
            sizeLimit: 1Gi
