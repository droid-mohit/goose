class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = [];
    this.targetSampleRate = 16000;
    this.batchSize = 1600;
  }

  process(inputs, outputs, parameters) {
    const input = inputs[0];
    if (!input || !input[0]) return true;

    const channelData = input[0];
    const inputSampleRate = sampleRate;

    if (inputSampleRate !== this.targetSampleRate) {
      const ratio = inputSampleRate / this.targetSampleRate;
      for (let i = 0; i < channelData.length; i += ratio) {
        const idx = Math.floor(i);
        if (idx < channelData.length) {
          this.buffer.push(channelData[idx]);
        }
      }
    } else {
      for (let i = 0; i < channelData.length; i++) {
        this.buffer.push(channelData[i]);
      }
    }

    if (this.buffer.length >= this.batchSize) {
      const samples = this.buffer.splice(0, this.batchSize);
      const pcm16 = new Int16Array(samples.length);
      for (let i = 0; i < samples.length; i++) {
        const s = Math.max(-1, Math.min(1, samples[i]));
        pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7FFF;
      }
      this.port.postMessage(pcm16.buffer, [pcm16.buffer]);
    }

    return true;
  }
}

registerProcessor("pcm-processor", PCMProcessor);
