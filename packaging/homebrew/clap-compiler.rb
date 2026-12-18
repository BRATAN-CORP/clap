# frozen_string_literal: true

# Homebrew packaging draft for the published PyPI source archive.
# This file has not been submitted to Homebrew/homebrew-core.
class ClapCompiler < Formula
  include Language::Python::Virtualenv

  desc "Zero-setup C/C++ compiler frontend"
  homepage "https://github.com/BRATAN-CORP/clap"
  url "https://files.pythonhosted.org/packages/c9/19/cda018a3ecc2e113338145bc2b35d1fdd351121be1b0520ed100ebc6aaa0/clap_compiler-0.187.0.tar.gz"
  sha256 "2d62c276941cf3c61dede7cbe4232ba77277e147e39fa93c2995d5d0df12b474"
  license "MIT"

  depends_on "cmake"
  depends_on "ninja"
  depends_on "python@3.13"

  def install
    virtualenv_install_with_resources
  end

  test do
    assert_match "clap #{version}", shell_output("#{bin}/clap --version")
    output = shell_output("#{bin}/clap completion bash")
    assert_match "bash completion for clap", output
  end
end
