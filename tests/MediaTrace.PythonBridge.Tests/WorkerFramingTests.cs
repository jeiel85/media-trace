using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.PythonBridge.Tests;

[TestClass]
public sealed class WorkerFramingTests
{
    private static MemoryStream StreamOf(string text) => new(Encoding.UTF8.GetBytes(text));

    private static MemoryStream StreamOfBytes(byte[] bytes) => new(bytes);

    [TestMethod]
    public async Task ReadAsync_ValidFrame_ReturnsPayloadBytes()
    {
        const string payload = "{\"a\":\"bcd\"}";
        int length = Encoding.UTF8.GetByteCount(payload);
        using var stream = StreamOf($"Content-Length: {length}\r\n\r\n{payload}");

        var reader = new WorkerFrameReader(stream);
        byte[]? result = await reader.ReadAsync(CancellationToken.None);

        Assert.IsNotNull(result);
        Assert.AreEqual(payload, Encoding.UTF8.GetString(result));
    }

    [TestMethod]
    public async Task ReadAsync_WithContentTypeHeader_IsAccepted()
    {
        const string payload = "{\"x\":1}";
        using var stream = StreamOf(
            $"Content-Length: {Encoding.UTF8.GetByteCount(payload)}\r\n"
            + "Content-Type: application/json; charset=utf-8\r\n\r\n"
            + payload);

        var reader = new WorkerFrameReader(stream);
        byte[]? result = await reader.ReadAsync(CancellationToken.None);

        Assert.IsNotNull(result);
        Assert.AreEqual(payload, Encoding.UTF8.GetString(result));
    }

    [TestMethod]
    public async Task ReadAsync_EmptyStream_ReturnsNull()
    {
        using var stream = new MemoryStream();
        var reader = new WorkerFrameReader(stream);

        byte[]? result = await reader.ReadAsync(CancellationToken.None);

        Assert.IsNull(result);
    }

    [TestMethod]
    public async Task ReadAsync_EofMidHeaders_Throws()
    {
        using var stream = StreamOf("Content-Length: 5\r\n");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_DuplicateHeader_Throws()
    {
        using var stream = StreamOf("Content-Length: 5\r\nContent-Length: 5\r\n\r\nabcde");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_UnsupportedHeader_Throws()
    {
        using var stream = StreamOf("Content-Length: 5\r\nX-Evil: yes\r\n\r\nabcde");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_MissingContentLength_Throws()
    {
        using var stream = StreamOf("Content-Type: application/json\r\n\r\n");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_HeaderMissingColon_Throws()
    {
        using var stream = StreamOf("GarbageHeaderNoColon\r\n\r\n");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_FrameLengthBelowMinimum_Throws()
    {
        using var stream = StreamOf("Content-Length: 1\r\n\r\nx");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_FrameLengthAboveMax_Throws()
    {
        using var stream = StreamOf("Content-Length: 1000\r\n\r\n");
        var reader = new WorkerFrameReader(stream, maxFrameBytes: 100);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_NonAsciiHeaderByte_Throws()
    {
        byte[] header = [.. Encoding.UTF8.GetBytes("Content-Length: 5"), 0xC3, 0xA9, (byte)'\r', (byte)'\n', (byte)'\r', (byte)'\n'];
        using var stream = StreamOfBytes(header);
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_HeadersExceedByteLimit_Throws()
    {
        string hugeValue = new('a', 9000);
        using var stream = StreamOf($"Content-Length: 5\r\nContent-Type: {hugeValue}\r\n\r\nabcde");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_TruncatedPayload_Throws()
    {
        using var stream = StreamOf("Content-Length: 10\r\n\r\nabc");
        var reader = new WorkerFrameReader(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => reader.ReadAsync(CancellationToken.None));
    }

    [TestMethod]
    public async Task ReadAsync_PythonGeneratedFrame_DecodesIdentically()
    {
        // Produced by the real Python FrameWriter (mediatrace_worker.protocol.framing)
        // encoding {"protocol":"1.0","kind":"request","id":"abc-1","method":"worker.health","params":{}} -
        // this is a genuine cross-language interop check, not just a hand-written fixture.
        const string base64 =
            "Q29udGVudC1MZW5ndGg6IDg1DQpDb250ZW50LVR5cGU6IGFwcGxpY2F0aW9uL2pzb247IGNoYXJzZXQ9dXRmLTgNCg0KeyJwcm90b2NvbCI6IjEuMCIsImtpbmQiOiJyZXF1ZXN0IiwiaWQiOiJhYmMtMSIsIm1ldGhvZCI6Indvcmtlci5oZWFsdGgiLCJwYXJhbXMiOnt9fQ==";
        byte[] frameBytes = Convert.FromBase64String(base64);
        using var stream = StreamOfBytes(frameBytes);
        var reader = new WorkerFrameReader(stream);

        byte[]? result = await reader.ReadAsync(CancellationToken.None);

        Assert.IsNotNull(result);
        string json = Encoding.UTF8.GetString(result);
        Assert.AreEqual(
            "{\"protocol\":\"1.0\",\"kind\":\"request\",\"id\":\"abc-1\",\"method\":\"worker.health\",\"params\":{}}",
            json);
    }

    [TestMethod]
    public async Task WriteAsync_ThenReadAsync_RoundTrips()
    {
        using var stream = new MemoryStream();
        var writer = new WorkerFrameWriter(stream);
        byte[] payload = Encoding.UTF8.GetBytes("{\"hello\":\"world\"}");

        await writer.WriteAsync(payload, CancellationToken.None);
        stream.Position = 0;
        var reader = new WorkerFrameReader(stream);
        byte[]? result = await reader.ReadAsync(CancellationToken.None);

        Assert.IsNotNull(result);
        CollectionAssert.AreEqual(payload, result);
    }

    [TestMethod]
    public async Task WriteAsync_MultipleFramesSequentially_AllRoundTrip()
    {
        using var stream = new MemoryStream();
        var writer = new WorkerFrameWriter(stream);
        byte[] first = Encoding.UTF8.GetBytes("{\"n\":1}");
        byte[] second = Encoding.UTF8.GetBytes("{\"n\":2}");

        await writer.WriteAsync(first, CancellationToken.None);
        await writer.WriteAsync(second, CancellationToken.None);
        stream.Position = 0;
        var reader = new WorkerFrameReader(stream);

        byte[]? firstRead = await reader.ReadAsync(CancellationToken.None);
        byte[]? secondRead = await reader.ReadAsync(CancellationToken.None);
        byte[]? thirdRead = await reader.ReadAsync(CancellationToken.None);

        CollectionAssert.AreEqual(first, firstRead);
        CollectionAssert.AreEqual(second, secondRead);
        Assert.IsNull(thirdRead);
    }

    [TestMethod]
    public async Task WriteAsync_PayloadTooSmall_Throws()
    {
        using var stream = new MemoryStream();
        var writer = new WorkerFrameWriter(stream);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => writer.WriteAsync([(byte)'x'], CancellationToken.None));
    }

    [TestMethod]
    public async Task WriteAsync_PayloadTooLarge_Throws()
    {
        using var stream = new MemoryStream();
        var writer = new WorkerFrameWriter(stream, maxFrameBytes: 10);

        await Assert.ThrowsExactlyAsync<WorkerFramingException>(
            () => writer.WriteAsync(new byte[100], CancellationToken.None));
    }
}
