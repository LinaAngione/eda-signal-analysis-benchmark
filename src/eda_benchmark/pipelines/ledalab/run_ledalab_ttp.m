function run_ledalab_ttp(input_file, output_file, ledalab_dir, amplitude_min_us)
% Esegue Ledalab 3.49 in batch ed esporta i picchi TTP selezionati.
%
% input_file deve contenere due colonne senza intestazione:
% tempo in secondi e conduttanza in microSiemens.
% peak_sample e' esportato con indicizzazione da zero, come nel database.

if nargin < 4
    amplitude_min_us = 0.01;
end

if ~ischar(input_file) || ~ischar(output_file) || ~ischar(ledalab_dir)
    error('I percorsi devono essere stringhe di caratteri.');
end
if ~isscalar(amplitude_min_us) || ~isfinite(amplitude_min_us) ...
        || amplitude_min_us < 0
    error('La soglia di ampiezza deve essere un numero finito non negativo.');
end
if ~isfile(input_file)
    error('File di input non trovato: %s', input_file);
end
if ~isfile(fullfile(ledalab_dir, 'Ledalab.m'))
    error('Installazione Ledalab non trovata: %s', ledalab_dir);
end

addpath(ledalab_dir);
Ledalab(input_file, 'open', 'text', 'analyze', 'none');

global leda2
if isempty(leda2) || ~isfield(leda2, 'current') ...
        || ~isfield(leda2.current, 'fileopen_ok') ...
        || ~leda2.current.fileopen_ok
    error('Ledalab non ha importato correttamente il segnale.');
end
if ~isfield(leda2, 'trough2peakAnalysis')
    error('Ledalab non ha prodotto il risultato trough-to-peak.');
end

peak_idx_matlab = leda2.trough2peakAnalysis.peaktime_idx(:);
peak_time_s = leda2.trough2peakAnalysis.peaktime(:);
amplitude_us = leda2.trough2peakAnalysis.amp(:);

valid = isfinite(peak_idx_matlab) & isfinite(peak_time_s) ...
    & isfinite(amplitude_us) & amplitude_us >= amplitude_min_us;
peak_idx_matlab = peak_idx_matlab(valid);
peak_time_s = peak_time_s(valid);
amplitude_us = amplitude_us(valid);

[peak_idx_matlab, order] = sort(peak_idx_matlab);
peak_time_s = peak_time_s(order);
amplitude_us = amplitude_us(order);

output_handle = fopen(output_file, 'wt');
if output_handle == -1
    error('Impossibile creare il file di output: %s', output_file);
end
output_cleanup = onCleanup(@() fclose(output_handle)); %#ok<NASGU>

fprintf(output_handle, 'peak_sample,peak_time_s,amplitude_us\n');
for event_idx = 1:length(peak_idx_matlab)
    peak_sample_zero_based = peak_idx_matlab(event_idx) - 1;
    fprintf(output_handle, '%d,%.17g,%.17g\n', ...
        peak_sample_zero_based, peak_time_s(event_idx), amplitude_us(event_idx));
end

fprintf('LEDALAB_VERSION=%s\n', leda2.intern.versiontxt);
fprintf('LEDALAB_SAMPLING_RATE_HZ=%.17g\n', leda2.data.samplingrate);
fprintf('LEDALAB_TTP_EVENTS=%d\n', length(peak_idx_matlab));
end
