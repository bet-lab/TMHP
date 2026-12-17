function run_scenario(inBin, fmuPath, outCsv, statusJson, step, stop, params, inNames, outNames)
%RUN_SCENARIO Run one compatibility scenario through the Simulink FMU block.
%   The model is built in code: one From Workspace block per input (held over each communication step),
%   the FMU block in co-simulation mode on the scenario's grid, and a root outport for every input the
%   block receives and every output it gives. The results go to outCsv (time, inputs, outputs, in that
%   order, at full precision) and what happened to statusJson; the command window goes to <stem>.log.
%   <stem>.started is written first, so the judge can tell a scenario MATLAB never reached.
%   INBIN holds raw little-endian float64 rows: time, then the inputs in INNAMES order. PARAMS is a cell
%   array of {name, value} rows; INNAMES and OUTNAMES are the FMU's ports in order. Run one scenario per
%   MATLAB session: the FMU's embedded Python does not survive a second simulation in the same process.

status = struct('release', version, 'loaded', false, 'inports', 0, 'outports', 0, 'simulated', false, 'written', false, ...
    'error_id', '', 'error_message', '', 'parameters', struct(), 'block_parameters', {{}}, 'notes', {{}});
startedFile = regexprep(statusJson, '\.status\.json$', '.started');
fid = fopen(startedFile, 'w');  % written and closed before anything can crash: a run MATLAB died in is not one it never reached
if fid >= 0
    fprintf(fid, '%s\n', version);
    fclose(fid);
else  % the run goes on: its log, status or result still show it ran, and the job log says why there is no marker
    fprintf(2, 'run_scenario: cannot write %s; a crash before the log is written will read as a run never started\n', startedFile);
end
logFile = regexprep(statusJson, '\.status\.json$', '.log');
if exist(logFile, 'file'), delete(logFile); end
diary(logFile);
mdl = 'tmhpCompat';
cleanup = onCleanup(@() finish(mdl));
try
    if bdIsLoaded(mdl), close_system(mdl, 0); end
    new_system(mdl);
    blk = [mdl '/FMU'];
    add_block('built-in/FMU', blk);
    [fmuDir, fmuBase, fmuExt] = fileparts(fmuPath);
    addpath(fmuDir);  % FMUName takes a file name on the path, not a path
    set_param(blk, 'FMUName', [fmuBase fmuExt]);
    status.loaded = true;
    set_param(blk, 'FMUSampleTime', num(step));
    try
        set_param(blk, 'FMUDebugLogging', 'on', 'FMUDebugLoggingRedirect', 'Display');
    catch e
        status.notes{end + 1} = ['FMU logging not set: ' e.message];
    end
    ph = get_param(blk, 'PortHandles');
    status.inports = numel(ph.Inport);
    status.outports = numel(ph.Outport);
    [status.parameters, status.block_parameters] = setParameters(blk, params);

    fid = fopen(inBin, 'r', 'ieee-le');
    data = fread(fid, [1 + numel(inNames), Inf], 'double')';
    fclose(fid);
    hws = get_param(mdl, 'ModelWorkspace');  % the values go in as doubles, never through text
    for i = 1:numel(inNames)
        src = sprintf('in_%d', i);
        assignin(hws, sprintf('u_%d', i), [data(:, 1), data(:, 1 + i)]);
        add_block('simulink/Sources/From Workspace', [mdl '/' src], ...
            'VariableName', sprintf('u_%d', i), 'Interpolate', 'off', ...
            'SampleTime', num(step), 'OutputAfterFinalValue', 'Holding final value');
        add_line(mdl, [src '/1'], sprintf('FMU/%d', i));
        add_block('simulink/Sinks/Out1', sprintf('%s/u_%d', mdl, i));
        add_line(mdl, [src '/1'], sprintf('u_%d/1', i));
    end
    for i = 1:numel(outNames)
        add_block('simulink/Sinks/Out1', sprintf('%s/y_%d', mdl, i));
        add_line(mdl, sprintf('FMU/%d', i), sprintf('y_%d/1', i));
    end
    set_param(mdl, 'SolverType', 'Fixed-step', 'Solver', 'FixedStepDiscrete', 'FixedStep', num(step), ...
        'StartTime', '0', 'StopTime', num(stop), 'SaveTime', 'on', 'SaveOutput', 'on', ...
        'OutputSaveName', 'yout', 'SaveFormat', 'Dataset', 'ReturnWorkspaceOutputs', 'on');
    out = sim(mdl, 'CaptureErrors', 'on');
    if isempty(out.ErrorMessage)
        status.simulated = true;
    else
        status.error_message = out.ErrorMessage;
        try
            status.error_id = out.SimulationMetadata.ExecutionInfo.ErrorDiagnostic.Diagnostic.identifier;
        catch
        end
    end
    status.written = writeResults(out.get('yout'), [inNames(:)', outNames(:)'], outCsv);
catch e
    status.error_id = e.identifier;
    status.error_message = getReport(e, 'extended', 'hyperlinks', 'off');
end
fid = fopen(statusJson, 'w');
fprintf(fid, '%s\n', jsonencode(status));
fclose(fid);
end

function finish(mdl)
diary('off');
if bdIsLoaded(mdl), close_system(mdl, 0); end
end

function text = num(value)
text = sprintf('%.17g', value);
end

function [applied, dialog] = setParameters(blk, params)
% Set each FMU parameter where the block shows it as a block parameter, and read it back.
applied = struct();
dialog = fieldnames(get_param(blk, 'DialogParameters'))';
for i = 1:size(params, 1)
    name = params{i, 1};
    value = params{i, 2};
    if ischar(value)
        text = ['''' strrep(value, '''', '''''') ''''];
    else
        text = num(value);
    end
    try
        set_param(blk, name, text);
        applied.(name) = get_param(blk, name);
    catch e
        applied.(name) = ['not set: ' e.message];
    end
end
end

function done = writeResults(yout, names, outCsv)
% Root outports in port order: the inputs first, then the outputs. Text at full precision; strings quoted.
% The rows go to a side file that is moved into place when complete: a write that fails leaves no result file.
done = false;
if isempty(yout) || yout.numElements == 0
    return;
end
t = yout{1}.Values.Time;
columns = cell(1, yout.numElements);
for i = 1:yout.numElements
    values = yout{i}.Values;
    if numel(values.Time) ~= numel(t) || any(values.Time ~= t)
        error('tmhp:compat:time', 'port %d logged other times than port 1', i);
    end
    columns{i} = squeeze(values.Data);
end
part = [outCsv '.part'];
fid = fopen(part, 'w');
if fid < 0
    error('tmhp:compat:write', 'cannot open %s for writing', part);
end
fprintf(fid, '%s\n', strjoin(['time', names], ','));
for k = 1:numel(t)
    cells = cell(1, numel(columns) + 1);
    cells{1} = num(t(k));
    for i = 1:numel(columns)
        cells{i + 1} = cellText(columns{i}, k);
    end
    fprintf(fid, '%s\n', strjoin(cells, ','));
end
[message, code] = ferror(fid);  % a full disk shows here or when fclose flushes the buffer
if fclose(fid) ~= 0 || code ~= 0
    error('tmhp:compat:write', 'writing %s failed: %s', part, message);
end
movefile(part, outCsv, 'f');  % without output arguments movefile raises on failure
done = true;
end

function text = cellText(column, k)
value = column(k);
if iscell(value)
    value = value{1};
end
if isstring(value) || ischar(value)
    text = ['"' strrep(char(value), '"', '""') '"'];
else  % logical as 0/1
    text = num(double(value));
end
end
