import numpy as np
import librosa
from scipy.signal import find_peaks
import hashlib

FFT_WINDOW_SIZE = 2048
HOP_LENGTH = 512
PEAK_MIN_HEIGHT = 20
TARGET_ZONE_T_SECONDS = 3
TARGET_ZONE_F_BINS = 100

def generate_fingerprints(filepath):
    """
    Generates a list of audio fingerprints for a given audio file.
    A fingerprint is a hash representing a pair of frequency peaks.

    Args:
        filepath (str): The path to the audio file.

    Returns:
        set: A set of unique fingerprints, where each is a tuple (hash, time_offset).
    """
    try:
        y, sr = librosa.load(filepath, mono=True)

        stft = librosa.stft(y, n_fft=FFT_WINDOW_SIZE, hop_length=HOP_LENGTH)
        spectrogram = np.abs(stft)

        peaks, _ = find_peaks(spectrogram.flatten(), height=PEAK_MIN_HEIGHT)
        
        peak_times, peak_freqs = np.unravel_index(peaks, spectrogram.shape)
        
        fingerprints = set()
        
        target_t_frames = int(TARGET_ZONE_T_SECONDS * sr / HOP_LENGTH)
        
        for i in range(len(peak_times)):
            anchor_time, anchor_freq = peak_times[i], peak_freqs[i]
            
            t_start = anchor_time + 1
            t_end = t_start + target_t_frames
            f_start = anchor_freq - (TARGET_ZONE_F_BINS // 2)
            f_end = anchor_freq + (TARGET_ZONE_F_BINS // 2)

            for j in range(i + 1, len(peak_times)):
                target_time, target_freq = peak_times[j], peak_freqs[j]
                
                if t_start <= target_time < t_end and f_start <= target_freq < f_end:
                    time_delta = target_time - anchor_time
                    
                    h = hashlib.sha1(f"{anchor_freq}:{target_freq}:{time_delta}".encode('utf-8'))
                    fingerprints.add((h.hexdigest()[:20], anchor_time))

        return fingerprints

    except Exception as e:
        print(f"Error processing {filepath}: {e}")
        return set()