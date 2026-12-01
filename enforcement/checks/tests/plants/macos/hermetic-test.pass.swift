let (data, _) = try await FakeWeather().data()
#expect(request.url == "https://api.vercel.com/v11/projects")
