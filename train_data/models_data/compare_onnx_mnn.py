"""Compare video7_fix ONNX vs MNN: dims + inference outputs on shared inputs."""
import numpy as np
import onnxruntime as ort
import MNN

ONNX = "/home/zhoulin/Huang/train_data/models_data/onnx/video7_fix_clean.onnx"
MNN_MODEL = "/home/zhoulin/Huang/train_data/models_data/MNN/video7_fix_clean.mnn"

# --- ONNX ---
sess = ort.InferenceSession(ONNX)
in_name = sess.get_inputs()[0].name
out_name = sess.get_outputs()[0].name
print(f"ONNX  : input {in_name}{sess.get_inputs()[0].shape} -> output {out_name}{sess.get_outputs()[0].shape}")

# --- MNN ---
interp = MNN.Interpreter(MNN_MODEL)
sess_m = interp.createSession()
in_m = interp.getSessionInput(sess_m)
out_m = interp.getSessionOutput(sess_m)
print(f"MNN   : input {in_m.getShape()} -> output {out_m.getShape()}")

num_obs = int(np.prod(in_m.getShape()))
num_act = int(np.prod(out_m.getShape()))

rng = np.random.RandomState(0)
max_err = 0.0
for scale in (1.0, 10.0):
    for _ in range(5):
        x = rng.randn(1, num_obs).astype(np.float32) * scale
        ref = sess.run([out_name], {in_name: x})[0]

        tmp = MNN.Tensor((1, num_obs), MNN.Halide_Type_Float, x.flatten(), MNN.Tensor_DimensionType_Caffe)
        in_m.copyFrom(tmp)
        interp.runSession(sess_m)
        y = np.array(out_m.getData(), dtype=np.float32).reshape(1, num_act)

        err = float(np.abs(ref - y).max())
        max_err = max(max_err, err)
        print(f"  scale={scale}: max|onnx-mnn| = {err:.3e}")

print(f"\nMAX diff across runs: {max_err:.3e}")
print("MATCH" if max_err < 1e-3 else "MISMATCH")
