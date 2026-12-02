function count = export_native_scr_count(algorithm, threshold, output_file)
% Calcola nSCR con l'esportazione originale, sull'intera registrazione.
global leda2
directory = fileparts(output_file);
previous_directory = pwd;
previous_events = leda2.data.events;
previous_export = leda2.set.export;
previous_filename = leda2.file.filename;
cleanup = onCleanup(@restore); %#ok<NASGU>
cd(directory);
[~, basename] = fileparts(tempname);
leda2.file.filename = [basename '.mat'];
native_file = [basename '_era.mat'];
times = leda2.data.time.data;
leda2.data.events.N = 1;
leda2.data.events.event = struct('time', times(1), 'nid', 1, ...
    'name', 'FULL_SIGNAL', 'userdata', []);
leda2.set.export.SCRstart = 0;
leda2.set.export.SCRend = times(end) - times(1);
leda2.set.export.SCRmin = threshold;
leda2.set.export.zscale = 0;
leda2.set.export.savetype = 1;
export_era;
native = load(native_file, 'results');
count = native.results.(algorithm).nSCR;
assert(isscalar(count) && isfinite(count) && count >= 0 && count == fix(count), ...
    'Conteggio nativo non valido.');
movefile(native_file, ['ledalab_' lower(algorithm) '_era.mat'], 'f');
    function restore
        leda2.file.filename = previous_filename;
        leda2.data.events = previous_events;
        leda2.set.export = previous_export;
        cd(previous_directory);
    end
end
