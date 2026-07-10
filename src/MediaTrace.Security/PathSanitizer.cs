using MediaTrace.Domain.ValueObjects;

namespace MediaTrace.Security;

public static class PathSanitizer
{
    private static readonly HashSet<string> ReservedWindowsNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
    };

    private static readonly HashSet<char> InvalidFileNameChars = new(
        Path.GetInvalidFileNameChars().Concat(new[] { '<', '>', ':', '"', '*', '?', '|', '/' }).Distinct());

    public static SafeFileName SanitizeFileName(string input)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(input);

        char[] sanitized = input.ToCharArray();
        for (int i = 0; i < sanitized.Length; i++)
        {
            if (InvalidFileNameChars.Contains(sanitized[i]) || char.IsControl(sanitized[i]))
                sanitized[i] = '_';
        }

        string result = new string(sanitized);

        result = result.Replace("..", "_");

        result = result.Trim('.', ' ');

        if (string.IsNullOrWhiteSpace(result))
            result = "_";

        if (result.Length > 200)
            result = result[..200];

        if (ReservedWindowsNames.Contains(Path.GetFileNameWithoutExtension(result)))
            result = $"_{result}";

        return new SafeFileName(result);
    }

    public static bool IsSubPath(string fullPath, string basePath)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(fullPath);
        ArgumentException.ThrowIfNullOrWhiteSpace(basePath);

        string fullNormalized = Path.GetFullPath(fullPath);
        string baseNormalized = Path.GetFullPath(basePath);

        if (!baseNormalized.EndsWith(Path.DirectorySeparatorChar))
            baseNormalized += Path.DirectorySeparatorChar;

        return fullNormalized.StartsWith(baseNormalized, StringComparison.OrdinalIgnoreCase)
            || string.Equals(fullNormalized, baseNormalized.TrimEnd(Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase);
    }

    public static string ComputeSafePath(string baseDirectory, string relativePath)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(baseDirectory);
        ArgumentException.ThrowIfNullOrWhiteSpace(relativePath);

        if (relativePath.Contains('\0'))
            throw new ArgumentException("Path contains null character.", nameof(relativePath));

        string combined = Path.Combine(baseDirectory, relativePath);
        string resolved = Path.GetFullPath(combined);

        if (!IsSubPath(resolved, baseDirectory))
            throw new InvalidOperationException("Resolved path escapes the base directory.");

        return resolved;
    }
}
