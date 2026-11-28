import numpy as np
import matplotlib.pyplot as plt
from scipy.spatial.transform import Rotation as R

text_file = "./dataset_extracted/seq01/trajectory.txt"

# Load: timestamp_ms, tx, ty, tz, qx, qy, qz, qw
data = np.loadtxt(text_file)
ts_ms = data[:, 0]
pos = data[:, 1:4]      # tx, ty, tz in meters
quats = data[:, 4:8]    # qx, qy, qz, qw

print(f"Frames: {len(data)} | Duration: {(ts_ms[-1] - ts_ms[0]) / 1000:.2f}s")
print(f"Start pos (m): {pos[0].round(4)} | End pos (m): {pos[-1].round(4)}")
print(f"Start quat: {quats[0].round(4)}")

fig = plt.figure(figsize=(9, 7))
ax = fig.add_subplot(111, projection="3d")

# Plot trajectory path
ax.plot(pos[:, 0], pos[:, 1], pos[:, 2], color="royalblue", linewidth=2, label="Path")
ax.scatter(*pos[0], color="green", s=60, label="Start")
ax.scatter(*pos[-1], color="red", s=60, label="End")

# Plot camera forward (Z) and up (Y) axes every 20 frames
rots = R.from_quat(quats).as_matrix()
step = max(1, len(pos) // 25)
scale = 0.05  # 5 cm axis arrows
for i in range(0, len(pos), step):
    p = pos[i]
    z_axis = rots[i][:, 2] * scale  # Optical axis (usually +Z in camera frame)
    ax.quiver(p[0], p[1], p[2], z_axis[0], z_axis[1], z_axis[2], color="darkorange", alpha=0.8)

# Keep 1:1:1 spatial proportions so paths aren't stretched
max_range = np.ptp(pos, axis=0).max() / 2.0
mid = pos.mean(axis=0)
ax.set_xlim(mid[0] - max_range, mid[0] + max_range)
ax.set_ylim(mid[1] - max_range, mid[1] + max_range)
ax.set_zlim(mid[2] - max_range, mid[2] + max_range)

ax.set_xlabel("X (m)")
ax.set_ylabel("Y (m)")
ax.set_zlabel("Z (m)")
ax.legend()
plt.title("Ground Truth 6DOF Trajectory")
plt.show()
