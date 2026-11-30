"""TD7 agent (TD3 + state-action embeddings SALE + LAP prioritised replay + policy checkpoints).

Adapted from ``drl_agent/scripts/policy/td7_agent.py`` and ``utils/buffer.py`` of
https://github.com/anurye/Mobile-Robot-Navigation-Using-Deep-Reinforcement-Learning-and-ROS
(MIT License, Copyright (c) 2024 Ahmed Nurye - see ``NOTICE.md`` in this package), which follows
the TD7 algorithm of Fujimoto et al., "For SALE: State-Action Representation Learning for Deep
Reinforcement Learning" (NeurIPS 2023).

Changes for APEx:

* works on any Gymnasium-style environment with a ``Box`` action space in [-1, 1] (here
  :class:`apex_rl.env.ApexNavEnv`), no ROS, no TensorBoard dependency (optional writer);
* hyper-parameters are one dataclass (:class:`TD7Config`) saved next to the model;
* the replay buffer stores float32 (half the memory of the original float64);
* ``save`` / ``load`` keep everything in one ``td7.pt`` file; :class:`TD7Policy` loads only the
  checkpoint actor + encoder for evaluation and deployment (CPU is fine for inference).

Training: ``python3 -m apex_rl.train_td7`` (uses the GPU when torch sees one).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


@dataclass
class TD7Config:
    # generic
    batch_size: int = 256
    buffer_size: int = 1_000_000
    discount: float = 0.99
    target_update_rate: int = 250
    exploration_noise: float = 1.0          # decays linearly to exploration_noise_min
    exploration_noise_min: float = 0.1
    exploration_noise_decay_steps: int = 500_000
    # TD3
    target_policy_noise: float = 0.2
    noise_clip: float = 0.5
    policy_freq: int = 2
    # LAP
    alpha: float = 0.4
    min_priority: float = 1.0
    # policy checkpoints
    use_checkpoints: bool = True
    max_eps_when_checkpointing: int = 20
    steps_before_checkpointing: int = 750_000
    reset_weight: float = 0.9
    # networks
    zs_dim: int = 256
    enc_hdim: int = 256
    enc_activ: str = "elu"
    encoder_lr: float = 3e-4
    critic_hdim: int = 256
    critic_activ: str = "elu"
    critic_lr: float = 3e-4
    actor_hdim: int = 256
    actor_activ: str = "relu"
    actor_lr: float = 3e-4

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_ACT = {"elu": F.elu, "relu": F.relu}


def avg_l1_norm(x: torch.Tensor, eps: float = 1e-8) -> torch.Tensor:
    return x / x.abs().mean(-1, keepdim=True).clamp(min=eps)


def lap_huber(x: torch.Tensor, min_priority: float = 1.0) -> torch.Tensor:
    return torch.where(x < min_priority, 0.5 * x.pow(2), min_priority * x).sum(1).mean()


class Actor(nn.Module):
    def __init__(self, state_dim: int, action_dim: int, zs_dim: int = 256, hdim: int = 256, activ: str = "relu"):
        super().__init__()
        self.activ = _ACT[activ]
        self.l0 = nn.Linear(state_dim, hdim)
        self.l1 = nn.Linear(zs_dim + hdim, hdim)
        self.l2 = nn.Linear(hdim, hdim)
        self.l3 = nn.Linear(hdim, action_dim)

    def forward(self, state: torch.Tensor, zs: torch.Tensor) -> torch.Tensor:
        a = avg_l1_norm(self.l0(state))
        a = torch.cat([a, zs], 1)
        a = self.activ(self.l1(a))
        a = self.activ(self.l2(a))
        return torch.tanh(self.l3(a))


class Encoder(nn.Module):
    def __init__(self, state_dim: int, action_dim: int, zs_dim: int = 256, hdim: int = 256, activ: str = "elu"):
        super().__init__()
        self.activ = _ACT[activ]
        self.zs1 = nn.Linear(state_dim, hdim)
        self.zs2 = nn.Linear(hdim, hdim)
        self.zs3 = nn.Linear(hdim, zs_dim)
        self.zsa1 = nn.Linear(zs_dim + action_dim, hdim)
        self.zsa2 = nn.Linear(hdim, hdim)
        self.zsa3 = nn.Linear(hdim, zs_dim)

    def zs(self, state: torch.Tensor) -> torch.Tensor:
        zs = self.activ(self.zs1(state))
        zs = self.activ(self.zs2(zs))
        return avg_l1_norm(self.zs3(zs))

    def zsa(self, zs: torch.Tensor, action: torch.Tensor) -> torch.Tensor:
        zsa = self.activ(self.zsa1(torch.cat([zs, action], 1)))
        zsa = self.activ(self.zsa2(zsa))
        return self.zsa3(zsa)


class Critic(nn.Module):
    def __init__(self, state_dim: int, action_dim: int, zs_dim: int = 256, hdim: int = 256, activ: str = "elu"):
        super().__init__()
        self.activ = _ACT[activ]
        self.q01 = nn.Linear(state_dim + action_dim, hdim)
        self.q1 = nn.Linear(2 * zs_dim + hdim, hdim)
        self.q2 = nn.Linear(hdim, hdim)
        self.q3 = nn.Linear(hdim, 1)
        self.q02 = nn.Linear(state_dim + action_dim, hdim)
        self.q4 = nn.Linear(2 * zs_dim + hdim, hdim)
        self.q5 = nn.Linear(hdim, hdim)
        self.q6 = nn.Linear(hdim, 1)

    def forward(self, state, action, zsa, zs) -> torch.Tensor:
        sa = torch.cat([state, action], 1)
        emb = torch.cat([zsa, zs], 1)
        q1 = torch.cat([avg_l1_norm(self.q01(sa)), emb], 1)
        q1 = self.q3(self.activ(self.q2(self.activ(self.q1(q1)))))
        q2 = torch.cat([avg_l1_norm(self.q02(sa)), emb], 1)
        q2 = self.q6(self.activ(self.q5(self.activ(self.q4(q2)))))
        return torch.cat([q1, q2], 1)


class LAPBuffer:
    """Replay buffer with loss-adjusted prioritised sampling (LAP)."""

    def __init__(self, state_dim: int, action_dim: int, device: torch.device, max_size: int = 1_000_000,
                 batch_size: int = 256, prioritized: bool = True):
        self.max_size, self.batch_size, self.device = int(max_size), batch_size, device
        self.ptr = self.size = 0
        self.state = np.zeros((self.max_size, state_dim), np.float32)
        self.action = np.zeros((self.max_size, action_dim), np.float32)
        self.next_state = np.zeros((self.max_size, state_dim), np.float32)
        self.reward = np.zeros((self.max_size, 1), np.float32)
        self.not_done = np.zeros((self.max_size, 1), np.float32)
        self.prioritized = prioritized
        self.priority = torch.zeros(self.max_size, device=device) if prioritized else None
        self.max_priority = 1.0
        self.ind = np.zeros(batch_size, np.int64)

    def add(self, state, action, next_state, reward: float, done: float) -> None:
        i = self.ptr
        self.state[i], self.action[i], self.next_state[i] = state, action, next_state
        self.reward[i], self.not_done[i] = reward, 1.0 - done
        if self.prioritized:
            self.priority[i] = self.max_priority
        self.ptr = (self.ptr + 1) % self.max_size
        self.size = min(self.size + 1, self.max_size)

    def sample(self):
        if self.prioritized:
            csum = torch.cumsum(self.priority[: self.size], 0)
            val = torch.rand(self.batch_size, device=self.device) * csum[-1]
            self.ind = torch.searchsorted(csum, val).clamp(max=self.size - 1).cpu().numpy()
        else:
            self.ind = np.random.randint(0, self.size, size=self.batch_size)
        t = lambda a: torch.as_tensor(a[self.ind], device=self.device)  # noqa: E731
        return t(self.state), t(self.action), t(self.next_state), t(self.reward), t(self.not_done)

    def update_priority(self, priority: torch.Tensor) -> None:
        priority = priority.reshape(-1).detach()
        self.priority[self.ind] = priority
        self.max_priority = max(float(priority.max()), self.max_priority)

    def reset_max_priority(self) -> None:
        self.max_priority = float(self.priority[: self.size].max())


class TD7Agent:
    def __init__(self, state_dim: int, action_dim: int, cfg: TD7Config | None = None, device: str | None = None,
                 writer: Any = None):
        self.cfg = c = cfg or TD7Config()
        self.state_dim, self.action_dim = state_dim, action_dim
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        dev = self.device

        def actor():
            return Actor(state_dim, action_dim, c.zs_dim, c.actor_hdim, c.actor_activ).to(dev)

        def critic():
            return Critic(state_dim, action_dim, c.zs_dim, c.critic_hdim, c.critic_activ).to(dev)

        def encoder():
            return Encoder(state_dim, action_dim, c.zs_dim, c.enc_hdim, c.enc_activ).to(dev)

        self.actor, self.actor_target, self.checkpoint_actor = actor(), actor(), actor()
        self.critic, self.critic_target = critic(), critic()
        self.encoder, self.fixed_encoder, self.fixed_encoder_target, self.checkpoint_encoder = (
            encoder(), encoder(), encoder(), encoder())
        for tgt, src in ((self.actor_target, self.actor), (self.checkpoint_actor, self.actor),
                         (self.critic_target, self.critic), (self.fixed_encoder, self.encoder),
                         (self.fixed_encoder_target, self.encoder), (self.checkpoint_encoder, self.encoder)):
            tgt.load_state_dict(src.state_dict())
        self.actor_optimizer = torch.optim.Adam(self.actor.parameters(), lr=c.actor_lr)
        self.critic_optimizer = torch.optim.Adam(self.critic.parameters(), lr=c.critic_lr)
        self.encoder_optimizer = torch.optim.Adam(self.encoder.parameters(), lr=c.encoder_lr)
        self.replay_buffer = LAPBuffer(state_dim, action_dim, dev, c.buffer_size, c.batch_size)
        self.exploration_noise = c.exploration_noise
        self.training_steps = 0
        # checkpoint tracking
        self.eps_since_update = 0
        self.timesteps_since_update = 0
        self.max_eps_before_update = 1
        self.min_return = 1e8
        self.best_min_return = -1e8
        # value clipping
        self.q_max, self.q_min = -1e8, 1e8
        self.max_target, self.min_target = 0.0, 0.0
        self.writer = writer

    # ------------------------------------------------------------------ acting
    def select_action(self, state: np.ndarray, use_checkpoint: bool = False, explore: bool = True) -> np.ndarray:
        with torch.no_grad():
            s = torch.as_tensor(np.asarray(state, np.float32).reshape(1, -1), device=self.device)
            if use_checkpoint:
                a = self.checkpoint_actor(s, self.checkpoint_encoder.zs(s))
            else:
                a = self.actor(s, self.fixed_encoder.zs(s))
            if explore:
                c = self.cfg
                if self.exploration_noise > c.exploration_noise_min:
                    self.exploration_noise -= (1 - c.exploration_noise_min) / c.exploration_noise_decay_steps
                a = a + torch.randn_like(a) * self.exploration_noise
            return a.clamp(-1, 1).cpu().numpy().flatten()

    # ------------------------------------------------------------------ learning
    def train(self) -> None:
        c = self.cfg
        self.training_steps += 1
        state, action, next_state, reward, not_done = self.replay_buffer.sample()

        # encoder (SALE): predict the next state's embedding from (state, action)
        with torch.no_grad():
            next_zs = self.encoder.zs(next_state)
        zs = self.encoder.zs(state)
        encoder_loss = F.mse_loss(self.encoder.zsa(zs, action), next_zs)
        self.encoder_optimizer.zero_grad()
        encoder_loss.backward()
        self.encoder_optimizer.step()

        # critic (TD3 target with clipped values)
        with torch.no_grad():
            t_zs = self.fixed_encoder_target.zs(next_state)
            noise = (torch.randn_like(action) * c.target_policy_noise).clamp(-c.noise_clip, c.noise_clip)
            next_action = (self.actor_target(next_state, t_zs) + noise).clamp(-1, 1)
            t_zsa = self.fixed_encoder_target.zsa(t_zs, next_action)
            q_next = self.critic_target(next_state, next_action, t_zsa, t_zs).min(1, keepdim=True)[0]
            q_target = reward + not_done * c.discount * q_next.clamp(self.min_target, self.max_target)
            self.q_max = max(self.q_max, float(q_target.max()))
            self.q_min = min(self.q_min, float(q_target.min()))
            f_zs = self.fixed_encoder.zs(state)
            f_zsa = self.fixed_encoder.zsa(f_zs, action)
        q = self.critic(state, action, f_zsa, f_zs)
        td = (q - q_target).abs()
        critic_loss = lap_huber(td, c.min_priority)
        self.critic_optimizer.zero_grad()
        critic_loss.backward()
        self.critic_optimizer.step()

        # LAP priorities
        self.replay_buffer.update_priority(td.max(1)[0].clamp(min=c.min_priority).pow(c.alpha))

        # actor (delayed)
        if self.training_steps % c.policy_freq == 0:
            a = self.actor(state, f_zs)
            actor_loss = -self.critic(state, a, self.fixed_encoder.zsa(f_zs, a), f_zs).mean()
            self.actor_optimizer.zero_grad()
            actor_loss.backward()
            self.actor_optimizer.step()

        # targets
        if self.training_steps % c.target_update_rate == 0:
            self.actor_target.load_state_dict(self.actor.state_dict())
            self.critic_target.load_state_dict(self.critic.state_dict())
            self.fixed_encoder_target.load_state_dict(self.fixed_encoder.state_dict())
            self.fixed_encoder.load_state_dict(self.encoder.state_dict())
            self.replay_buffer.reset_max_priority()
            self.max_target, self.min_target = self.q_max, self.q_min

        if self.writer is not None and self.training_steps % 1000 == 0:
            self.writer.add_scalar("td7/critic_loss", float(critic_loss), self.training_steps)
            self.writer.add_scalar("td7/encoder_loss", float(encoder_loss), self.training_steps)
            self.writer.add_scalar("td7/q_max", self.q_max, self.training_steps)

    def end_episode(self, ep_timesteps: int, ep_return: float) -> None:
        """Call after every episode once training has started. With checkpoints the agent trains in
        batches between episodes and keeps the policy whose worst episode return is best."""
        if not self.cfg.use_checkpoints:
            return
        self.eps_since_update += 1
        self.timesteps_since_update += ep_timesteps
        self.min_return = min(self.min_return, ep_return)
        if self.min_return < self.best_min_return:
            self._train_and_reset()                     # this policy is already worse: stop evaluating it
        elif self.eps_since_update == self.max_eps_before_update:
            self.best_min_return = self.min_return
            self.checkpoint_actor.load_state_dict(self.actor.state_dict())
            self.checkpoint_encoder.load_state_dict(self.fixed_encoder.state_dict())
            self._train_and_reset()

    def _train_and_reset(self) -> None:
        for _ in range(self.timesteps_since_update):
            if self.training_steps == self.cfg.steps_before_checkpointing:
                self.best_min_return *= self.cfg.reset_weight
                self.max_eps_before_update = self.cfg.max_eps_when_checkpointing
            self.train()
        self.eps_since_update = 0
        self.timesteps_since_update = 0
        self.min_return = 1e8

    # ------------------------------------------------------------------ files
    _NETS = ("actor", "actor_target", "checkpoint_actor", "critic", "critic_target", "encoder", "fixed_encoder",
             "fixed_encoder_target", "checkpoint_encoder", "actor_optimizer", "critic_optimizer", "encoder_optimizer")

    def save(self, path: Path) -> None:
        state = {n: getattr(self, n).state_dict() for n in self._NETS}
        state.update(cfg=self.cfg.to_dict(), dims=(self.state_dim, self.action_dim), training_steps=self.training_steps,
                     exploration_noise=self.exploration_noise, best_min_return=self.best_min_return,
                     max_eps_before_update=self.max_eps_before_update, targets=(self.min_target, self.max_target),
                     q_range=(self.q_min, self.q_max))
        torch.save(state, path)

    @classmethod
    def load(cls, path: Path, device: str | None = None) -> "TD7Agent":
        st = torch.load(path, map_location=device or "cpu", weights_only=False)
        agent = cls(*st["dims"], TD7Config(**st["cfg"]), device=device)
        for n in cls._NETS:
            getattr(agent, n).load_state_dict(st[n])
        agent.training_steps, agent.exploration_noise = st["training_steps"], st["exploration_noise"]
        agent.best_min_return, agent.max_eps_before_update = st["best_min_return"], st["max_eps_before_update"]
        agent.min_target, agent.max_target = st["targets"]
        agent.q_min, agent.q_max = st["q_range"]
        return agent


class TD7Policy:
    """Deterministic driver from a saved ``td7.pt`` (checkpoint actor when checkpoints are used)."""

    def __init__(self, path: str | Path, device: str = "cpu"):
        st = torch.load(path, map_location=device, weights_only=False)
        cfg = TD7Config(**st["cfg"])
        sd, ad = st["dims"]
        use_ckpt = cfg.use_checkpoints
        self.actor = Actor(sd, ad, cfg.zs_dim, cfg.actor_hdim, cfg.actor_activ)
        self.encoder = Encoder(sd, ad, cfg.zs_dim, cfg.enc_hdim, cfg.enc_activ)
        self.actor.load_state_dict(st["checkpoint_actor" if use_ckpt else "actor"])
        self.encoder.load_state_dict(st["checkpoint_encoder" if use_ckpt else "fixed_encoder"])
        self.actor.eval()
        self.encoder.eval()

    def __call__(self, obs: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            s = torch.as_tensor(np.asarray(obs, np.float32).reshape(1, -1))
            return self.actor(s, self.encoder.zs(s)).numpy().flatten()
