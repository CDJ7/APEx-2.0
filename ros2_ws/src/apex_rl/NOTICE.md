# Third-party code in apex_rl

## TD7 agent (`apex_rl/td7.py`, training loop in `apex_rl/train_td7.py`)

Adapted from **Mobile-Robot-Navigation-Using-Deep-Reinforcement-Learning-and-ROS** by Ahmed Nurye,
https://github.com/anurye/Mobile-Robot-Navigation-Using-Deep-Reinforcement-Learning-and-ROS
(files `src/drl_agent/scripts/policy/td7_agent.py`, `train_td7_agent.py`, `utils/buffer.py`,
`config/hyperparameters.yaml`; commit of 2025-05-31). Changes: no ROS / TensorBoard dependency,
one config dataclass, float32 replay buffer, single-file save / load, a deterministic policy
loader for evaluation. The algorithm is TD7 by Fujimoto et al., "For SALE: State-Action
Representation Learning for Deep Reinforcement Learning", NeurIPS 2023.

```
MIT License

Copyright (c) 2024 Ahmed Nurye

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Looked at, nothing copied

These were read for ideas only - they have **no licence file**, so their code may not be reused
without the authors' permission:

* https://github.com/CzJaewan/rl_local_planner (SAC local planner, multi-robot, ROS 1)
* https://github.com/stoneMan349/Reinforcement-learning-for-multi-AGV-pathfinding (grid multi-AGV)

https://github.com/Nicolasalan/reinforcement (MIT, DDPG, ROS 1 Noetic) was reviewed as well;
nothing taken from it so far.
