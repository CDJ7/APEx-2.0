# apex_rl

Learning-Based Navigation for the TurtleBot 4: a fast 2D **training environment built from
`lab.yaml`**, a hand-written baseline driver, evaluation on fixed seeds, PPO training with
Stable-Baselines3 and **TD7** training (off-policy, GPU-capable; adapted from an MIT-licensed ROS 2
project - see [`NOTICE.md`](NOTICE.md)). The stage plan, results and next steps are in
[`docs/RL_NAVIGATION.md`](../../../docs/RL_NAVIGATION.md).

| Module | What |
|---|---|
| `world.py` | lab geometry as boxes, vectorised lidar ray-caster (keepout island as virtual walls), collision / keepout checks |
| `env.py` | `ApexNavEnv` (Gymnasium): episodes along loop-router waypoints, kinematics with Nav2-like acceleration limits, observation (47), action (2), reward, domain randomisation; `EnvConfig` holds every number |
| `baseline.py` | `WaypointFollower` - the bar a learned policy must beat |
| `evaluate.py` | `python3 -m apex_rl.evaluate --policy baseline\|random\|sb3:<model.zip>\|td7:<td7.pt>` - success / collision / keepout / timeout rates, time, clearance; pictures of failures |
| `train.py` | `python3 -m apex_rl.train --timesteps 3000000 --envs 8 --out runs/ppo_apex` - PPO, best model on held-out seeds, checkpoints |
| `td7.py` | `TD7Agent` (TD3 + SALE state-action embeddings + LAP prioritised replay + policy checkpoints), `TD7Config` (all hyper-parameters, defaults from the reference project), `TD7Policy` (deterministic driver from a saved `td7.pt`) |
| `train_td7.py` | `python3 -m apex_rl.train_td7 --timesteps 2000000 --out runs/td7_apex` - random actions for `--start` steps, then TD7; evaluates on the held-out seeds every `--eval-every` steps (`eval.csv`, `best_td7.pt`); uses CUDA when torch sees a GPU (`--device cpu` to force) |
| `plot.py` | picture of an episode (lab, obstacles, router path, driven path) |

```bash
python3 -m pip install -r ros2_ws/src/apex_rl/requirements.txt
cd ros2_ws && export PYTHONPATH=$(ls -d src/apex_* | tr '\n' ':')
python3 -m apex_rl.evaluate --policy baseline
python3 -m apex_rl.train --timesteps 3000000 --envs 8 --out runs/ppo_apex
python3 -m apex_rl.evaluate --policy sb3:runs/ppo_apex/best_model.zip --episodes 200 --plots runs/ppo_apex/plots
python3 -m apex_rl.train_td7 --timesteps 2000000 --out runs/td7_apex          # GPU if available
python3 -m apex_rl.evaluate --policy td7:runs/td7_apex/best_td7.pt --episodes 200
```

### TD7 vs PPO

PPO (on-policy) needs many parallel environments and millions of steps; the networks are small, so
it gains little from a GPU. TD7 (off-policy) reuses every step from a 1 M-step replay buffer and
does one gradient step per environment step with 256-wide networks - it learns from far fewer
environment steps and **does** use a GPU (e.g. an RTX 3060 Ti; the environment itself stays on the
CPU). The reference project reports good lidar navigation results with it in Gazebo. Both write
policies that `evaluate.py` scores on the same held-out seeds, so they can be compared directly.
Status: pipeline tested (unit test + a 6 000-step smoke run on CPU); **no full training run yet**.

Other repositories reviewed for ideas (none copied; two have no licence): see [`NOTICE.md`](NOTICE.md).

Use the environment directly:

```python
from apex_rl.env import ApexNavEnv, EnvConfig
env = ApexNavEnv(EnvConfig(max_obstacles=2))
obs, info = env.reset(seed=0)
obs, reward, terminated, truncated, info = env.step(env.action_space.sample())
```

No ROS needed. Tests: `ros2_ws/tests/test_rl_world.py`, `test_rl_env.py` (incl. a TD7 train / save / load round trip).
**Not yet:** a ROS node to run a trained policy (Gazebo validation, then the robot - behind
Nav2's collision monitor; RA-16).
