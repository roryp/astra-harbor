// Small original procedural sound effects, no assets or music downloads.
// AudioContext is only created/resumed in a trusted user gesture.
export class HarborSound {
  constructor(muted = false) {
    this.muted = muted;
    this.context = null;
    this.master = null;
  }

  async unlock() {
    try {
      if (!this.context) {
        const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
        if (!Context) return;
        this.context = new Context();
        const ctx = this.context;
        this.master = ctx.createGain();
        this.master.gain.value = this.muted ? 0 : 0.48;
        this.master.connect(ctx.destination);
        this.motor = ctx.createOscillator();
        this.motor.type = 'triangle';
        this.motor.frequency.value = 44;
        this.motorGain = ctx.createGain();
        this.motorGain.gain.value = 0;
        this.motor.connect(this.motorGain).connect(this.master);
        this.motor.start();
        const length = Math.floor(ctx.sampleRate * 2);
        this.noise = ctx.createBuffer(1, length, ctx.sampleRate);
        const data = this.noise.getChannelData(0);
        let last = 0;
        for (let i = 0; i < length; i++) {
          last = last * 0.74 + (Math.random() * 2 - 1) * 0.26;
          data[i] = last;
        }
        this.water = ctx.createBufferSource();
        this.water.buffer = this.noise;
        this.water.loop = true;
        this.waterFilter = ctx.createBiquadFilter();
        this.waterFilter.type = 'bandpass';
        this.waterFilter.frequency.value = 650;
        this.waterFilter.Q.value = 0.45;
        this.waterGain = ctx.createGain();
        this.waterGain.gain.value = 0;
        this.water.connect(this.waterFilter).connect(this.waterGain).connect(this.master);
        this.water.start();
      }
      if (this.context.state === 'suspended') await this.context.resume();
    } catch {
      // Unsupported or blocked Web Audio must never prevent sailing.
    }
  }

  setMuted(value) {
    this.muted = value;
    if (this.master) this.master.gain.setTargetAtTime(value ? 0 : 0.48, this.context.currentTime, 0.025);
  }

  update(speed, active) {
    if (!this.context || !this.motorGain || !this.waterGain) return;
    const t = this.context.currentTime;
    const amount = Math.min(1, Math.abs(speed) / 10.5);
    this.motor.frequency.setTargetAtTime(45 + 65 * amount, t, 0.08);
    this.motorGain.gain.setTargetAtTime(active ? 0.035 + 0.075 * amount : 0, t, 0.08);
    this.waterGain.gain.setTargetAtTime(active ? 0.07 * amount : 0, t, 0.08);
    this.waterFilter.frequency.setTargetAtTime(420 + 600 * amount, t, 0.12);
  }

  tone(hz, delay, length, volume, type = 'sine', endHz = hz) {
    if (!this.context || this.context.state !== 'running' || this.muted) return;
    const ctx = this.context, t = ctx.currentTime + delay;
    const oscillator = ctx.createOscillator(), gain = ctx.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(hz, t);
    oscillator.frequency.exponentialRampToValueAtTime(endHz, t + length);
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.linearRampToValueAtTime(volume, t + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
    oscillator.connect(gain).connect(this.master);
    oscillator.start(t); oscillator.stop(t + length + 0.02);
    oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
  }

  splash() {
    if (!this.context || this.context.state !== 'running' || this.muted || !this.noise) return;
    const ctx = this.context, t = ctx.currentTime;
    const source = ctx.createBufferSource(), filter = ctx.createBiquadFilter(), gain = ctx.createGain();
    source.buffer = this.noise;
    filter.type = 'bandpass'; filter.frequency.value = 850; filter.Q.value = 0.48;
    gain.gain.setValueAtTime(0.13, t); gain.gain.exponentialRampToValueAtTime(0.001, t + 0.24);
    source.connect(filter).connect(gain).connect(this.master);
    source.start(t); source.stop(t + 0.25);
    source.onended = () => { source.disconnect(); filter.disconnect(); gain.disconnect(); };
  }
  pickup() { this.splash(); this.tone(523.25, 0.04, 0.24, 0.19); this.tone(783.99, 0.16, 0.35, 0.14); }
  deliver() { this.tone(392, 0, 0.8, 0.18); this.tone(784, 0, 0.55, 0.09); this.tone(587.33, 0.2, 0.85, 0.12); }
  impact() { this.tone(92, 0, 0.22, 0.22, 'triangle', 38); this.splash(); }
}
