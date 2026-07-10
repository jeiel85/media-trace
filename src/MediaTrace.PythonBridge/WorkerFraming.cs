using System.Text;

namespace MediaTrace.PythonBridge;

/// <summary>
/// Raised when an IPC frame violates the protocol contract. Mirrors
/// <c>mediatrace_worker.protocol.framing.FramingError</c> on the Python side - both
/// implementations must reject/accept the exact same byte sequences for the worker
/// and host to interoperate correctly.
/// </summary>
public sealed class WorkerFramingException(string message) : Exception(message);

/// <summary>
/// Reads <c>Content-Length: N\r\n...\r\n&lt;json&gt;</c>-framed messages from a stream.
/// A byte-for-byte port of <c>python/src/mediatrace_worker/protocol/framing.py</c>'s
/// <c>FrameReader</c>: same header size cap, same strict-ASCII header validation, same
/// duplicate/unsupported-header rejection, same frame-length bounds.
/// </summary>
public sealed class WorkerFrameReader(Stream stream, int maxFrameBytes = 8 * 1024 * 1024)
{
    private const int MaxHeaderBytes = 8 * 1024;

    private readonly Stream _stream = stream;
    private readonly int _maxFrameBytes = maxFrameBytes;

    /// <summary>Reads one frame's JSON payload as UTF-8 bytes, or null at a clean stream EOF.</summary>
    public async Task<byte[]?> ReadAsync(CancellationToken ct)
    {
        var headers = new Dictionary<string, string>(StringComparer.Ordinal);
        var consumed = 0;
        while (true)
        {
            byte[] line = await ReadLineAsync(ct).ConfigureAwait(false);
            if (line.Length == 0)
            {
                if (headers.Count == 0)
                    return null;
                throw new WorkerFramingException("unexpected EOF in headers");
            }
            consumed += line.Length;
            if (consumed > MaxHeaderBytes)
                throw new WorkerFramingException("headers exceed limit");
            if (IsBlankLine(line))
                break;

            string text = DecodeStrictAscii(line);
            int colon = text.IndexOf(':');
            if (colon < 0)
                throw new WorkerFramingException("invalid header");
            string normalizedName = text[..colon].Trim().ToLowerInvariant();
            string value = text[(colon + 1)..].Trim();
            if (!headers.TryAdd(normalizedName, value))
                throw new WorkerFramingException($"duplicate header: {normalizedName}");
        }

        foreach (string key in headers.Keys)
        {
            if (key is not ("content-length" or "content-type"))
                throw new WorkerFramingException("unsupported header");
        }

        if (!headers.TryGetValue("content-length", out string? lengthText)
            || !int.TryParse(lengthText, out int length))
            throw new WorkerFramingException("missing or invalid Content-Length");
        if (length < 2 || length > _maxFrameBytes)
            throw new WorkerFramingException("frame length outside limit");

        return await ReadExactlyAsync(length, ct).ConfigureAwait(false);
    }

    private async Task<byte[]> ReadLineAsync(CancellationToken ct)
    {
        var buffer = new List<byte>();
        var single = new byte[1];
        while (true)
        {
            int read = await _stream.ReadAsync(single.AsMemory(0, 1), ct).ConfigureAwait(false);
            if (read == 0)
                break; // EOF
            buffer.Add(single[0]);
            if (single[0] == (byte)'\n')
                break;
            if (buffer.Count > MaxHeaderBytes)
                break; // let the caller's consumed-bytes check raise a clear error
        }
        return [.. buffer];
    }

    private static bool IsBlankLine(byte[] line) =>
        (line.Length == 2 && line[0] == (byte)'\r' && line[1] == (byte)'\n')
        || (line.Length == 1 && line[0] == (byte)'\n');

    private static string DecodeStrictAscii(byte[] line)
    {
        foreach (byte b in line)
        {
            if (b > 0x7F)
                throw new WorkerFramingException("invalid header");
        }
        return Encoding.ASCII.GetString(line);
    }

    private async Task<byte[]> ReadExactlyAsync(int length, CancellationToken ct)
    {
        var buffer = new byte[length];
        var offset = 0;
        while (offset < length)
        {
            int read = await _stream.ReadAsync(buffer.AsMemory(offset, length - offset), ct).ConfigureAwait(false);
            if (read == 0)
                throw new WorkerFramingException("unexpected EOF in payload");
            offset += read;
        }
        return buffer;
    }
}

/// <summary>
/// Writes <c>Content-Length: N\r\n...\r\n&lt;json&gt;</c>-framed messages to a stream.
/// A port of <c>python/src/mediatrace_worker/protocol/framing.py</c>'s <c>FrameWriter</c>.
/// </summary>
public sealed class WorkerFrameWriter(Stream stream, int maxFrameBytes = 8 * 1024 * 1024) : IDisposable
{
    private readonly Stream _stream = stream;
    private readonly int _maxFrameBytes = maxFrameBytes;
    private readonly SemaphoreSlim _lock = new(1, 1);

    public async Task WriteAsync(byte[] jsonPayload, CancellationToken ct)
    {
        if (jsonPayload.Length < 2 || jsonPayload.Length > _maxFrameBytes)
            throw new WorkerFramingException("frame length outside limit");

        byte[] header = Encoding.ASCII.GetBytes(
            $"Content-Length: {jsonPayload.Length}\r\nContent-Type: application/json; charset=utf-8\r\n\r\n");

        await _lock.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            await _stream.WriteAsync(header, ct).ConfigureAwait(false);
            await _stream.WriteAsync(jsonPayload, ct).ConfigureAwait(false);
            await _stream.FlushAsync(ct).ConfigureAwait(false);
        }
        finally
        {
            _lock.Release();
        }
    }

    public void Dispose() => _lock.Dispose();
}
