"""Train a TD7 policy on ApexNavEnv (off-policy; uses the GPU when torch sees one, e.g. an RTX 3060 Ti).

    python3 -m apex_rl.train_td7 --timesteps 2000000 --out runs/td7_apex
    python3 -m apex_rl.train_td7 --timesteps 6000 --start 2000 --out /tmp/td7_smoke --eval-every 2000   # pipeline check
    tensorboard --logdir runs/td7_apex/tb

The loop follows the reference training node (anurye/Mobile-Robot-Navigation-Using-Deep-Reinforcement-
Learning-and-ROS, MIT, see NOTICE.md): random actions for the first ``--start`` steps, then the policy
with decaying exploration noise; with policy checkpoints (default) the networks train between episodes
and the kept ("checkpoint") policy is the one whose worst episode return was best.

Writes ``<out>/td7.pt`` (everything, to resume), ``best_td7.pt`` (best mean return on the held-out
evaluation seeds), ``config.json`` and ``eval.csv``. Then:

    python3 -m apex_rl.evaluate --policy td7:<out>/best_td7.pt --episodes 200

Training seeds start at ``--seed`` (0); evaluation seeds at 10 000, never seen in training.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from apex_rl.env import ApexNavEnv, EnvConfig
from apex_rl.evaluate import EVAL_SEED_BASE, evaluate


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--timesteps", type=int, default=2_000_000)
    ap.add_argument("--start", type=int, default=25_000, help="random-action steps before training")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("runs/td7_apex"))
    ap.add_argument("--eval-every", type=int, default=50_000, help="steps between evaluations")
    ap.add_argument("--eval-episodes", type=int, default=50)
    ap.add_argument("--device", default=None, help="cuda / cpu (default: cuda if available)")
    ap.add_argument("--no-checkpoints", action="store_true", help="train every step instead of between episodes")
    ap.add_argument("--resume", type=Path, help="continue from a saved td7.pt (replay buffer starts empty)")
    args = ap.parse_args(argv)

    import torch

    from apex_rl.td7 import TD7Agent, TD7Config, TD7Policy

    args.out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    cfg = TD7Config(use_checkpoints=not args.no_checkpoints)
    env_cfg = EnvConfig()
    env = ApexNavEnv(env_cfg)
    sd, ad = env.observation_space.shape[0], env.action_space.shape[0]
    writer = None
    try:                                   # TensorBoard logs only when tensorboard is installed
        from torch.utils.tensorboard import SummaryWriter
        writer = SummaryWriter(str(args.out / "tb"))
    except ImportError:
        print("tensorboard not installed - training without TensorBoard logs (pip install tensorboard)")
    agent = TD7Agent.load(args.resume, args.device) if args.resume else TD7Agent(sd, ad, cfg, args.device, writer)
    agent.writer = writer
    print(f"TD7 on {agent.device}: obs {sd}, actions {ad}")
    (args.out / "config.json").write_text(json.dumps({"env": env_cfg.to_dict(), "td7": agent.cfg.to_dict(),
                                                      "timesteps": args.timesteps, "start": args.start,
                                                      "seed": args.seed}, indent=2, default=str))
    csv = args.out / "eval.csv"
    csv.write_text("step,mean_return,success_rate,collision_rate,keepout_rate,wall_s\n")
    best = -1e9
    t0 = time.time()
    episode = 0
    obs, _ = env.reset(seed=args.seed)
    ep_ret, ep_len, next_eval = 0.0, 0, args.eval_every
    for t in range(1, args.timesteps + 1):
        training = t > args.start
        a = agent.select_action(obs) if training else env.action_space.sample()
        nobs, r, term, trunc, _ = env.step(a)
        agent.replay_buffer.add(obs, a, nobs, r, float(term))     # a time-out is not a terminal state
        obs, ep_ret, ep_len = nobs, ep_ret + r, ep_len + 1
        if training and not agent.cfg.use_checkpoints:
            agent.train()
        if term or trunc:
            if training:
                agent.end_episode(ep_len, ep_ret)
            if writer is not None:
                writer.add_scalar("rollout/ep_return", ep_ret, t)
            episode += 1
            obs, _ = env.reset(seed=args.seed + episode)
            ep_ret, ep_len = 0.0, 0
            if training and t >= next_eval:
                next_eval += args.eval_every
                agent.save(args.out / "td7.pt")
                res = evaluate(TD7Policy(args.out / "td7.pt"), env_cfg, args.eval_episodes, EVAL_SEED_BASE)
                with csv.open("a") as f:
                    f.write(f"{t},{res['mean_reward']:.3f},{res['success_rate']:.3f},{res['collision_rate']:.3f},"
                            f"{res.get('keepout_rate', 0.0):.3f},{time.time() - t0:.0f}\n")
                if writer is not None:
                    writer.add_scalar("eval/success_rate", res["success_rate"], t)
                    writer.add_scalar("eval/mean_return", res["mean_reward"], t)
                print(f"step {t:>9}  eval: success {res['success_rate']:6.1%}  collision {res['collision_rate']:5.1%}"
                      f"  return {res['mean_reward']:8.2f}  ({time.time() - t0:.0f} s)", flush=True)
                if res["mean_reward"] > best:
                    best = res["mean_reward"]
                    agent.save(args.out / "best_td7.pt")
    agent.save(args.out / "td7.pt")
    if not (args.out / "best_td7.pt").exists():
        agent.save(args.out / "best_td7.pt")
    print(f"saved {args.out / 'td7.pt'} and best_td7.pt - evaluate with:\n"
          f"  python3 -m apex_rl.evaluate --policy td7:{args.out / 'best_td7.pt'} --episodes 200")
    return 0


if __name__ == "__main__":
    sys.exit(main())
