function writeMot(path, t, plates, minFz)
%WRITEMOT Write an OpenSim external-loads file (.mot) from per-plate samples, in the shared vocabulary.
%   movetrics.writeMot(PATH, T, PLATES)            % minFz defaults to 20 N
%   movetrics.writeMot(PATH, T, PLATES, MINFZ)
%   T is the time column in s (the FDT clock). PLATES is a struct array, one element per plate (1 or 2), with fields
%   plate, fx, fy, fz (N), mx, my, mz (N*m), each a column the length of T, in the plate frame (the values
%   movetrics.readStudioCsv returns as data.p1_ForceX etc., or movetrics.convertFrames returns). A plate that measures
%   no twist about the vertical (F1-3D S) may say so in a field noTwist = true: its torque is then written as 0.
%   The force is that of the floor on the person, the opposite of what the plate measures.
%   Columns: time, then per plate n: n_ground_force_vx/vy/vz, n_ground_force_px/py/pz, n_ground_torque_x/y/z.
%   OpenSim's ground frame (Y up): X = room x (right), Y = up, Z = -room y (back); metres and newtons. The point is the
%   CoP in the room, the torque the free moment about the vertical through the CoP: Tz = mz + x*fy + y*fx (both parts add
%   because these signs turn fy against the FDT's own, but not mz).
%   Plate centres in the room, X right and Y front, for an F1-3D pair side by side (own x to the right, y to the back):
%   plate 1 (0.175, 0.300) m, plate 2 (0.525, 0.300) m. Use write_mot in Python for plates that lie in another way.
%   Below MINFZ a plate's force and torque are 0 and its point is the plate centre.
%   A recording with a gap, or with a value missing (NaN) on one plate, is refused (errors movetrics:writeMot:gap and
%   movetrics:writeMot:missing): OpenSim needs a uniform clock, a missing sample is not 0 N, and this writer
%   does not resample or split. Rows that repeat the row before them, time included, are left out. Matches
%   movetrics_fdt.writers.write_mot on the same input (tests/run_tests.m).
if nargin < 4, minFz = 20; end
t = t(:);
n = numel(t);
if n == 0
    error('movetrics:writeMot', 'There are no samples to write.');
end
if n > 1
    dt = diff(t);
    if any(dt < 0)
        error('movetrics:writeMot', 'The time runs backwards: these are two recordings, or the rows are out of order.');
    end
    period = median(dt(dt > 0));
    if any(dt > 1.5 * period)
        error('movetrics:writeMot:gap', ['The recording has a gap (%d step(s) longer than 1.5 periods). OpenSim needs ' ...
              'a uniform clock: split the recording at the gap first.'], nnz(dt > 1.5 * period));
    end
end
centres = struct('plate', {1, 2}, 'xy', {[0.175 0.300], [0.525 0.300]});
[~, order] = sort([plates.plate]);
plates = plates(order);
header = {'time'};
block = zeros(n, 1 + 9 * numel(plates));
block(:, 1) = t - t(1);
for k = 1:numel(plates)
    p = plates(k);
    if ~any([centres.plate] == p.plate)
        error('movetrics:writeMot', 'No layout for plate %d (the Studio layout has plates 1 and 2).', p.plate);
    end
    c = centres([centres.plate] == p.plate).xy;
    for name = {'fx', 'fy', 'fz', 'mx', 'my', 'mz'}
        if numel(p.(name{1})) ~= n
            error('movetrics:writeMot', 'plate %d %s has %d values, the time column has %d.', p.plate, name{1}, numel(p.(name{1})), n);
        end
    end
    if any(isnan([p.fx(:); p.fy(:); p.fz(:); p.mx(:); p.my(:); p.mz(:)]))
        error('movetrics:writeMot:missing', 'Plate %d has missing samples (NaN). Split the recording there first.', p.plate);
    end
    fx = p.fx(:); fy = p.fy(:); fz = p.fz(:); mx = p.mx(:); my = p.my(:); mz = p.mz(:);
    [x, y] = movetrics.plateCop(fx, fy, fz, mx, my, minFz);
    tz = mz + x .* fy + y .* fx;
    if isfield(p, 'noTwist') && ~isempty(p.noTwist) && p.noTwist, tz = zeros(n, 1); end
    low = isnan(x) | fz < minFz;
    % The push on the plate is fx to the right and -fy to the back, y of the CoP counts to the back, and OpenSim's z points
    % to the back. The floor pushes the person the other way.
    cols = [0 - fx, fz, fy, c(1) + x, zeros(n, 1), y - c(2), zeros(n, 1), tz, zeros(n, 1)];
    cols(low, :) = repmat([0 0 0 c(1) 0 -c(2) 0 0 0], nnz(low), 1);
    block(:, 2 + 9 * (k - 1):1 + 9 * k) = cols;
    header = [header, {sprintf('%d_ground_force_vx', p.plate), sprintf('%d_ground_force_vy', p.plate), ...
                       sprintf('%d_ground_force_vz', p.plate), sprintf('%d_ground_force_px', p.plate), ...
                       sprintf('%d_ground_force_py', p.plate), sprintf('%d_ground_force_pz', p.plate), ...
                       sprintf('%d_ground_torque_x', p.plate), sprintf('%d_ground_torque_y', p.plate), ...
                       sprintf('%d_ground_torque_z', p.plate)}]; %#ok<AGROW>
end
% Studio repeats rows after a hole. A repeated row says nothing new; two different rows at one time contradict each other.
same = [false; diff(block(:, 1)) == 0];
if any(same)
    if any(any(block(same, :) ~= block([same(2:end); false], :)))
        error('movetrics:writeMot', 'Two rows have one time and different values.');
    end
    block = block(~same, :);
    n = size(block, 1);
end
[~, stem] = fileparts(path);
fid = fopen(path, 'w');
if fid < 0, error('movetrics:writeMot', 'Cannot write %s', path); end
cleaner = onCleanup(@() fclose(fid));
fprintf(fid, '%s\nversion=1\nnRows=%d\nnColumns=%d\ninDegrees=yes\nendheader\n', stem, n, numel(header));
fprintf(fid, '%s\n', strjoin(header, sprintf('\t')));
fmt = [repmat('%.6f\t', 1, size(block, 2) - 1), '%.6f\n'];
fprintf(fid, fmt, block');
end
