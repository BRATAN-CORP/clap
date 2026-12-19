# frozen_string_literal: true

# Homebrew packaging draft for the published PyPI source archive.
# This file has not been submitted to Homebrew/homebrew-core.
class ClapCompiler < Formula
  include Language::Python::Virtualenv

  desc "Zero-setup C/C++ compiler frontend"
  homepage "https://github.com/BRATAN-CORP/clap"
  url "https://files.pythonhosted.org/packages/6f/90/4d6b561a3c657c891f5b6ef2becf42d32a9659e2c866878268d3fe82e7c1/clap_compiler-0.209.0.tar.gz"
  sha256 "bb2ef2e68092c50dfda2de1cb6b667bb60a4b74c8a8029218c771bc165c4341a"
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
